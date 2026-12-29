# sim/ — the simulation harness and its evidence records

This directory holds the reproducible xschem + ngspice + sky130 harness and the
results it produces. Two rules from the root `CLAUDE.md` shape everything here:

- **Verification is the product.** No claim without a testbench. Every recorded
  result carries the PVT corner matrix (−40/27/125 °C, ±10 % supply, process
  corners) unless the record states why a subset was used — the runner
  *enforces* that by refusing to write a subset record without a
  `--subset-reason`.
- **`sim/` is append-only evidence.** Records, netlist snapshots and corner
  evidence are never edited, deleted or moved. A
  re-run — even one that corrects a mistake — mints a new record id; a
  correction points at what it replaces via a `Supersedes` field. The runner
  refuses to start if the record id it would mint already exists on disk.

The harness itself (`sim/bin/`, `sim/pdk.json`, `sim/spiceinit`, `sim/xschemrc`)
is ported from [`sky130-bandgap`](https://github.com/2AMLogic/sky130-bandgap)'s
own `sim/` (issue #17), whose directory layout, record-id scheme, and
summary-record fields it reuses unchanged, so the two repos' evidence trails
read as one house convention. Anything specific to *this* repo's own design
(the experiments under `sim/*/` themselves) is new, not ported.

---

## Quick start (cold machine)

```bash
# 1. install the pinned PDK (~1 min; see sim/pdk.json for the pin)
pip install ciel==2.6.1
ciel enable --pdk-family sky130 -l sky130_fd_pr f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7

# 2. sanity-check the toolchain and PDK resolution
python3 sim/bin/corner-run.py --print-env

# 3. run the harness smoke test over the full PVT matrix (45 points; submitted to the
#    batch fleet as one klt sim request per sweep, never a serial loop on this host)
python3 sim/bin/corner-run.py sim/bias-core-smoke

# 4. run the PNP mismatch Monte Carlo (local + global-process; submitted to the
#    batch fleet as one klt sim deck-list request, ~2 min)
python3 sim/pnp-mismatch/run_pnp_mismatch.py --wait-for-capacity 600
```

Prerequisites, all machine-level (not vendored here): `ngspice`, `xschem`,
`klt` (klayout-tools; the harness netlists through `klt netlist`, never raw `xschem`),
`ciel`, `python3` (3.9+, standard library only).

### Driving the tools by hand

```bash
source sim/bin/pdk-env.sh      # exports PDK_ROOT, PDK, SKY130_MODEL_LIB, XSCHEM_RCFILE
xschem --rcfile "$XSCHEM_RCFILE" sim/bias-core-smoke/testbench/tb_bias_core_smoke.sch
cp sim/spiceinit ./.spiceinit  # ngspice needs these settings to read PDK libs
```

`sim/bin/pdk-env.sh` is a thin wrapper around `corner-run.py --print-env`, so
interactive sessions and the runner resolve the PDK identically.

---

## How the harness is wired

| Piece | File | Role |
|---|---|---|
| PDK pin | `sim/pdk.json` | open_pdks commit, variant, model-library path, the process-corner names that actually exist in the PDK library |
| ngspice settings | `sim/spiceinit` | `ngbehavior=hsa` etc. required to read the sky130 libs; the bespoke campaigns render it into per-point `.spiceinit` inputs and `options.ngspice_init` lines, and hand-driven ngspice copies it as `./.spiceinit` — the corner runner itself goes through `klt sim`, which supplies its own init |
| xschem config | `sim/xschemrc` | project-local rc that sources the PDK's own xschemrc (so `sky130_fd_pr/*.sym` resolves) plus `design/*.sym`, and keeps generated netlists out of the tracked tree |
| corner runner | `sim/bin/corner-run.py` | netlist → `klt sim` request (fleet or local) → grade → record |
| shared helpers | `sim/bin/sim_common.py` | generic helpers bespoke Monte Carlo scripts reuse (PDK resolution glue, log rendering, mismatch-point sweep builders) |
| env helper | `sim/bin/pdk-env.sh` | `source` it for interactive xschem/ngspice work |
| experiment | `sim/<slug>/experiment.json` | what is being claimed, which corners, which measurements and their limits |

**One caveat on `ng_nomodcheck`:** skipping ngspice's BSIM4 parameter check also hides invalid model cards — the sky130 `01v8` `ss` corner gives bin 41 a negative `Pclm`, which the check would refuse and which otherwise surfaces only as a `singular matrix` on the device ([`docs/upstream/sky130-01v8-ss-negative-pclm.md`](../docs/upstream/sky130-01v8-ss-negative-pclm.md)).

**PDK resolution order**: `$PDK_ROOT` → `default_pdk_root` (`~/.ciel`) from
`sim/pdk.json`; variant from `$PDK` → `variant` in `sim/pdk.json`. No other
install location is searched. The runner resolves the PDK directory symlink
back to its ciel version hash and **refuses to run against a version other
than the pin** unless `--allow-pdk-mismatch` is passed — in which case the
record says so. `--print-env` (and so `pdk-env.sh`) has no override: it always
refuses a mismatched tree. `design/netlist.py` applies the same check.

**What the runner injects** (so one testbench serves the whole matrix): the
`.lib <models> <corner>` include, `.temp`, `.param vsup=<supply>`, `.option`s
from the manifest, and the `.control` block that runs the analyses, evaluates
each measurement expression into a `meas_<name>` vector and prints it. The
testbench schematic therefore contains no corner, no temperature, no numeric
supply and no analysis block.

**Per-corner artifacts**: each corner's `.log` embeds the exact deck that was
fed to ngspice (prefixed with `|`) plus raw stdout/stderr, so a record is
auditable without regenerating anything. Scratch decks and xschem output live
in the gitignored `sim/build/`; only the netlist snapshot, the per-corner logs
and the record are committed.

---

## Directory / naming convention

```
sim/
  README.md                          # this file
  pdk.json                           # PDK version pin
  spiceinit                          # ngspice init settings
  xschemrc                           # project-local xschem config
  bin/
    corner-run.py                    # PVT corner runner
    evidence_store.py                # fail-closed client for the fleet artifact store
    sim_common.py                    # shared helpers for bespoke run_*.py scripts
    pdk-env.sh                       # `source` for interactive use
  build/                             # gitignored scratch (decks, xschem netlists)
  <experiment-slug>/                 # e.g. bias-core-smoke, pnp-mismatch
    experiment.json                  # manifest: claim, corners, measurements, limits
                                      # (corner-runner experiments only -- bespoke
                                      # Monte Carlo scripts skip this, see below)
    testbench/                       # xschem schematic(s) / bespoke .spice deck(s)
    netlist-snapshots/
      <record-id>.spice              # frozen netlist used for this record
    corners/
      <record-id>/
        <corner-id>.log              # deck + raw ngspice output per point
                                      # CLOSED: records from before the artifact-store
                                      # change only. No runner writes here any more and
                                      # CI rejects additions -- new runs store these
                                      # bytes off-repo (see below)
    records/
      <record-id>.md                 # append-only summary record (human)
      <record-id>.json               # same record, machine-readable
```

- **`<experiment-slug>`** — kebab-case name for the claim under test. One
  directory per distinct claim, not per run.
- **`<record-id>`** — `<YYYYMMDD>-<HHMMSS>-<short-git-sha>` in UTC. The same id
  ties together the netlist snapshot, the per-corner logs and both record
  files for one run. Re-runs mint a new id.
- **`<corner-id>`** — `<process>_<temp>c_<supply>v` for PVT-matrix experiments
  (e.g. `ss_-40c_2.97v`), or a Monte-Carlo-specific id (e.g.
  `tt_mm_27c_nosupply`) for bespoke scripts.
- **`testbench/`** is not versioned per record. If a testbench change could
  affect comparability across records, say so in the new record (the frozen
  netlist snapshot is what actually pins what ran).

## Summary record fields

Each run writes `records/<record-id>.md` (and a `.json` twin with every parsed
number, limit and verdict, for tooling):

| Field | Meaning |
|---|---|
| Record ID | matches the filename, the snapshot and the `corners/` subdirectory |
| Experiment | slug + title from the manifest |
| Claim | which spec parameter/line this substantiates — `spec/target-spec.md` holds only DR-003's two ratified rows and no complete ratified table exists yet (`spec/porting-plan.md` §4 item 4), so every current record is harness bring-up / pre-spec evidence, stated as such in its own claim text |
| Netlist provenance | `schematic` (`design/…`, `sim/…/testbench/…`) — `extracted` (post-layout) is not used yet, no layout exists in this repo |
| DUT source | which bytes of the DUT export ran: the working tree's, or one committed revision read with `git show` (`sim/iq-top` `--dut-revision`, sha256 recorded) so a successor holds the circuit while the PDK pin changes (the tool versions can change too; a record states which, never "only the PDK") against the record it supersedes; such a record's `predecessor_deck_comparison` states whether each saved deck's DUT section is byte-identical to that record's committed deck |
| PDK | variant + open_pdks commit actually used, whether it matches `sim/pdk.json`, and the model library path. On a fleet record the `pdk` block also carries `fleet_pdk` (the SET of open_pdks stamps the *runners* reported), `fleet_pdk_jobs`/`fleet_pdk_reporting` (its coverage) and `fleet_matches_pin` — a three-state `match`/`mismatch`/`not-reported` verdict of those stamps against the pin. `not-reported` is **not** a mismatch: it means no runner named a commit, so there was nothing to compare. An equal commit identifies the open_pdks build only; it is not proof the runner's model library is byte-identical to the host's, and `environment.models_lib_sha256` is client-scope, so it is not fleet-side evidence. |
| Tools | ngspice / xschem / OS / python versions used |
| Repo state | short sha, branch, and whether the working tree was dirty at run time |
| Corner matrix run | the (process, temperature, supply) points actually executed; must be the full PVT matrix unless a subset reason is recorded |
| Statistical convention | N samples and sigma level for distribution claims (e.g. Monte Carlo mismatch); `N/A` for corner-matrix claims |
| Result | per-corner pass/fail with measured values, plus an overall verdict |
| Links | testbench, manifest, netlist snapshot, raw logs, json record |
| Timestamp / author | UTC timestamp and who (human or agent) ran it |
| Supersedes | prior `<record-id>` this corrects or re-runs; `(none)` otherwise |

**`supersedes` in the `.json` twin (issue #353).** New records store a falsy value
(`null`) when there is no predecessor; `(none)` is the *rendered* markdown fallback only
(`rec['supersedes'] or '(none)'`) and is never written into the JSON. Records committed
before this rule are append-only evidence and keep their legacy encodings, which all
mean "no predecessor": `null`, `""`, `"(none)"`, and an absent key. A corpus consumer
must treat all four as falsy. Runners declare `--author`/`--supersedes` through
`sim_common.add_record_args()`; `sim/bin/test_supersedes_contract.py` guards the contract.

### Append-only rule

`records/*`, `netlist-snapshots/*` and `corners/*` files (flat and nested
layouts alike, including logs, batch request files, summaries and compressed
waveforms) are never edited, deleted or moved after creation — this applies
even to typo fixes, because the append-only guarantee is the whole point of an
evidence trail. Corrections mint a new record that references the prior one via
**Supersedes**. A record whose overall verdict is FAIL is still valid,
committed evidence (see `sim/bias-core-smoke/`'s own first record) — it is not
edited, loosened, or deleted just because the result was unwelcome; a genuine
circuit finding gets a follow-up issue instead (see that experiment's own
`experiment.json` `notes` field).

**Correction process.** To fix or redo a run, preserve the old evidence
byte-for-byte and append a new run: mint a new `<record-id>` with its own
record, snapshot and corner evidence, and point at the old one via
**Supersedes**. Never overwrite, delete or relocate the old files. Live
testbenches, campaign drivers, `experiment.json` and READMEs are not evidence
and remain editable.

**Re-running a superseded record whose circuit has since changed.** A
like-for-like comparison has to change one thing, so
`corner-run.py --netlist-snapshot sim/<experiment>/netlist-snapshots/<record-id>.spice`
runs that record's own frozen netlist instead of netlisting the live
testbench (whose DUT may now be a later circuit revision). Only a committed
`netlist-snapshots/*.spice` file is accepted. The new record's
`Netlist provenance` names the archived snapshot, a `Netlist source` line
names it again together with the live testbench that was *not* netlisted,
and the `.json` twin carries both under `experiment.archived_netlist`
(`snapshot`, `live_testbench_not_netlisted`); `links.archived_netlist` points
at the same file. Combine it with `--supersedes <that record-id>`.

**A campaign record whose decks live per request.** `corner-run.py`'s
snapshot is one deck; a fleet campaign such as `sim/por-comparator-thresholds`
commits one deck and request per sweep rate under
`netlist-snapshots/<record-id>/`. Its driver's `run --replay-record <id>`
re-submits those archived decks instead of netlisting the live tree, and
`record --supersedes <id>` writes a `predecessor` block (the archived deck's sha256
against each worker's own verified netlist closure -- unverified, not assumed, when
the worker returns none -- request equivalence, what held, what
changed, per-corner old / new / delta) that the Markdown renders as a
Predecessor comparison -- the same one-thing-changes rule, at campaign scope
(issue #678).

**The supply-ramp campaign replays the same way** (one deck per ramp rate, so
the flag names the record, not a file). `sim/supply-ramp-top/run_ramp_campaign.py
run --netlist-snapshot <record-id>` resubmits that committed record's own
`netlist-snapshots/<record-id>/<variant>_<rate>.spice` decks byte-for-byte instead of
netlisting the live testbench and splicing the live DUT export; without `--variant` it
replays exactly the variant(s) that record ran. Every deck and request is read from
HEAD, the predecessor's record must name that snapshot directory and variant, and each
frozen request must equal what the live manifest builds minus `batch.capacity_wait_s`
-- a drifted manifest refuses the replay rather than silently re-grading. `record`
then refuses to be written without `--supersedes <record-id>`. The record's
`experiment.archived_netlist` names the snapshot, and `archived_netlist_replay`
carries each deck's sha256, whether the submitted deck matched it, the XMN1 line
actually run and that deck's diff against a live build today (so a reader sees the
circuit revision difference the PDK comparison is made against).
`run_reassert_diagnosis.py run --netlist-snapshot <record-id>` splices each case's
diagnostic additions into the source campaign's frozen deck the same way; its source
record is `experiment.json`'s `reassert_diagnosis.source_record`. Every diagnosis
request also carries `options.waveform_vectors` = its deck's own `.save` set (taken
only when that set covers every vector the grading reads; otherwise the waveform is
exported whole, as before): klt's default `save all` makes an unfiltered diagnosis
waveform hold every node of the flattened design, which is how two cases of
`20261220-133952-d81c4953-reassert-diagnosis` ran to 3.5 GB and 2.0 GB and came back
ungraded. The saved set, the simulation and the measurements are untouched. A rerun of
only such cases (`run --only CASE ...`) is recorded with `record --reuse <record-id>`,
as in the solver sweep: the committed record's other cases are reused verbatim (a
`reuse` block, a `graded by` matrix column, `reused_*` links), and the recorder refuses
unless the re-graded decks hash as that record's and the requests differ from its
archived ones only in the waveform export.

`run_accuracy_mc.py` builds one deck per term instead of netlisting one testbench,
so it carries the same switch in its own layout: `run --netlist-snapshot
<record-id>` ships that record's committed decks, and `record --supersedes
<record-id>` / `compare --supersedes <record-id>` verify the run directory
against those bytes before writing. The record carries `archived_netlist`
(`snapshot`, `snapshot_record`, `decks_verified`) and a `Netlist source` line;
see `sim/temp-core-accuracy-mc/README.md`.

### Re-rendering a record from its twin

`sim/bin/test_record_footer.py` (self-checks workflow) keeps the two halves of
a record accountable to each other: every committed record that its renderer
can still re-render is re-rendered from the `.json` twin alone and its trailer
checked against `sim_common.record_footer_lines()` — one canonical append-only
sentence, `Timestamp / author` and `Supersedes` taken from the `.json`, no
private wording. That is a **property check on the trailer, not a
byte-equality check**: a re-render is allowed to differ from the committed
`.md` (deliberate renderer-wording changes, and link-bullet order following
the `links` dict), so the contract is "it renders and the trailer has the
canonical properties", not "it reproduces the file byte for byte".

Some committed records cannot be re-rendered at all (eleven as of
November 2026): their renderer resolves a `links` or record key by hard
subscript that the record does not carry, because the key was added to the
schema or the renderer after the record was written. These stay valid
committed evidence; the live list is `RENDER_EXCLUSIONS` in
`sim/bin/test_record_footer.py`, each entry pinned with the missing key and
the reason. The set is **open**, not a historical footnote — growth comes from
a renderer gaining a hard subscript, which retroactively breaks records
already committed, as commit `7023a693` did to two of them the day after they
were committed. The test therefore fails loudly, naming the record and the
key, on any unregistered breakage, on a registry entry that no longer raises,
and on a derived corpus floor that such a change can no longer net out
against. Renderers whose committed records are all in the registry keep
trailer coverage through a synthetic fixture doc built in the test. The three
hand-written records with no `.json` twin (`brownout-top`'s fleet timeout and
`supply-ramp-top`'s local probe and fleet refusal) are outside the round-trip
set by construction — they have no renderer at all.

### New evidence goes to the artifact store

New runs do not commit raw bytes — this holds for **every** runner in the repo,
with no exception and no per-runner opt-out. `corner-run.py` and all eleven
bespoke `run_*.py` drivers stage their per-corner logs, traces, per-sample CSVs
and fleet reports in the git-ignored `sim/.work/.stage/<slug>/<record-id>/`,
store them with `klt artifact put` (via `sim/bin/evidence_store.py`), and commit
only:

- `manifests/artifacts/<slug>-<record-id>.manifest.json` — every `uri` is
  `artifact:<key>`; and
- `manifests/artifacts/<slug>-<record-id>.summary.md` — name, size and sha256
  per stored object.

The record's `links` name those two files as `artifact_manifest` /
`artifact_summary`, in place of the old `corners_dir` (a record written before a
runner was routed through the store still carries `corners_dir`, so a reader of
`links` must accept both shapes). Check the stored bytes with
`klt artifact verify manifests/artifacts/<slug>-<record-id>.manifest.json`.

A run whose every unit was refused by the fleet stages no bytes; its record is
written with `artifact_manifest` / `artifact_summary` set to `null` rather than
an empty manifest.

**One exception, for a campaign that declares spec rows.** When a
`corner-run.py` measurement carries a `spec_row`, the run's klt netlist, request
and report are also preserved in the tree, under
`sim/<slug>/netlist-snapshots/<record-id>/batch/` (the report as
`klt-report.json`), beside the append-only record: that envelope is the
citable evidence `manifests/sky130-temp-por.json` and the item-8 inventory name
for the row, so it has to be readable from a clean checkout. The netlist is
byte-exact and hashes to the envelope's `provenance.input.content_hash`. Only
`klt.stderr` and the corner logs of such a run go to the store -- a preserved
file that was also a stored object of the same experiment fails
`check_artifact_manifests.py`. `sim/dr003-rows-startup-check/` is the worked
example; `run_ramp_campaign.py endpoints` (`sim/supply-ramp-top/`, issue #616,
DR-011) is the second, preserving its envelope under
`netlist-snapshots/<record-id>-endpoints/batch/` the same way.

**Fail closed, no fallback.** If `$KLT_ARTIFACT_BROKER` is unset, the worker's
`klt` lacks `artifact put`/`verify`, or the broker is unreachable, the run exits
nonzero and commits nothing. `corner-run.py` checks before simulating; each
`run`/`record` driver checks in both `run` (before anything is submitted to the
fleet) and `record` (before it writes anything); the two single-command runners
(`bias-core-op-branch/run_op_branch.py`, `pnp-mismatch/run_pnp_mismatch.py`)
check first thing in `main()`, before the PDK is even resolved, and skip the
check only for `--dry-run` / `--probe`, which submit nothing to the fleet and
write no record. If the put fails after the grid ran, the staged bytes stay in
`sim/.work/.stage/` for a retry and no manifest, summary or record is written.
There is no flag that commits bytes instead. The broker URL is never written to
the repo. The fleet workers set `$KLT_ARTIFACT_BROKER` and carry a recent enough
`klt`; CI does not call it.

`sim/bin/evidence_store.py --selftest` asserts the fail-closed property for
every one of those runners by invoking each with `$KLT_ARTIFACT_BROKER` unset,
so a new runner that forgets the check fails the self-checks workflow.

CI (`.github/scripts/check_artifact_manifests.py`) validates the manifests'
schema, accepts only `artifact:` URIs, fails if a stored object's bytes are also
tracked within the same experiment, and rejects `s3://` / `arn:aws:` strings
under `manifests/`. Object names are klt staging paths
(`sim/.work/.stage/<experiment>/…`, gitignored), so byte identity is scoped by
experiment slug: a runner committing its own raw bytes still fails, while
byte-identical files across different experiments (e.g. the 4-line clean-pass
corner stubs, which differ only in the corner name) are distinct evidence, not
duplication. One exemption: a tracked path under the closed
`sim/<experiment>/corners/` tree does not trip the same-experiment byte
rule — `check_records_append_only.py` (`CLOSED_TO_ADDITIONS`) already makes
those trees closed historical evidence, nothing in them can be added, edited,
moved or removed (#325), so a copy there is pre-store history a
same-experiment re-run cannot avoid re-creating, not a live second copy; the
two gates are complementary, not contradictory. A batch `request.json` is a
deterministic function of an unchanged grid: the re-derived bytes equal the
committed bytes exactly, yet no edit may touch either copy (#397). Unnamed or
unattributable object names fail safe. Evidence committed before this change
stays where it is.

**The rule is enforced, not only documented.**
`.github/scripts/check_records_append_only.py` fails a change that *adds* any
file under `sim/*/corners/` — that directory is closed, historical evidence
only. A runner that quietly writes raw bytes in-tree is caught by CI rather
than noticed later in a diff.

CI enforces this rule in the self-checks workflow
(`.github/scripts/check_records_append_only.py`): the protected
`sim/*/records/*`, `sim/*/netlist-snapshots/*` and `sim/*/corners/*` blobs
are diffed against a Git baseline with rename detection disabled, and any
modification, deletion or rename/move (including a move out of those
directories, which shows as a deletion) of an existing evidence blob fails
the run, with the paths listed — even when the edited file is still
well-formed. New paths, testbenches, runner scripts, experiment manifests and
documentation stay editable. The baseline is the merge base with the target branch for pull
requests, the pushed-from commit (`before`) for pushes to `main`, and the
empty tree for an initial push (no prior commit exists, so nothing can be
violated yet); history that cannot be resolved fails the check with the
fetch needed to fix it.

---

## Current experiments

| Experiment | Kind | What it proves |
|---|---|---|
| `sim/bias-core-smoke/` | `sim/bin/corner-run.py` + `experiment.json` | Harness bring-up for issue #17: the ported runner drives THIS repo's own `design/bias_core.sch` through xschem/ngspice across the full 45-point PVT matrix (5 process × 3 temp × 3 supply). Not a spec claim (no complete ratified `spec/target-spec.md` yet). Current-pin record (open_pdks `f6eeac7`): `20261219-190040-40d0352d`, 45/45 PASS on the first record's own netlist (which was 43/45 at the old pin); on the current design, `20261121-113508-50e1d37f`, 44/45. |
| `sim/bias-core-startup/` | `sim/bin/corner-run.py` + `experiment.json` | Issue #19: `bias_core` reaches its intended branch (`VREF` ≈ 1.25 V, ~1 µA quiescent, `BIAS_OK` asserted) from a **physical 0 V cold start** — a `tran … uic` supply ramp instead of a cold `.op` — at every point of the full 45-point PVT matrix. This is the branch-selection claim `bias-core-smoke`'s `.op` cannot make (see below). Not a spec claim. Current-pin records: `20261219-191702-c0b4434a` (the August netlist, pre-#455) and `20261219-193133-b079bba8` (the current design), both 45/45 PASS. |
| `sim/bias-core-op-branch/` | bespoke `run_op_branch.py` | Issue #19: diagnoses the two `.op` FAILs in `bias-core-smoke`'s first record. Sweeps the supply in 10 mV steps at `tt`/27 °C under four *numerical* variants of the same circuit (KLU vs. sparse solver, gmin vs. source stepping, `.nodeset` seed) and checks each off-branch point for **physicality** (supply-current sign, internal-node magnitude). Verdict: solver artifact, not a second stable state. Current-pin record: `20261113-160939-9211b20a` under this directory, same verdict (the ID also exists under `sim/pnp-mismatch/`). |
| `sim/temp-core-startup/` | `sim/bin/corner-run.py` + `experiment.json` | Issue #22: `temp_core` (co-instantiated with `bias_core`, sharing `IBIAS` per DR-010) reaches its intended branch (`PTAT`/`CTAT` tracking `design/temp_core.md`'s own spot-check shape, positive supply current, loop nodes `NA`/`NB` inside the rails) from a **physical 0 V cold start**, `EN` tied high through the whole ramp, at the full 45-point PVT matrix. Replaces `design/temp_core.md`'s own retired cold-`.op` spot check, same class of fix as `bias-core-startup`. Current-pin records, both Overall FAIL: `20261219-222024-9cef910a` (the August netlist) 41/45 PASS and `20261219-223706-33b50139` (the current design) 38/45. The FAILs show the same non-physical signature `bias-core-op-branch` diagnosed for `bias_core`; the cause is not established at the points themselves (see `docs/characterization-report.md` 3.1.1.1 and `design/temp_core.md`). History, old pin: `20260826-053032-ee63b45`, 42/45. Not a spec claim. |
| `sim/temp-core-startup-en-delayed/` | `sim/bin/corner-run.py` + `experiment.json` | Issue #22: same testbench and method as `temp-core-startup`, but `EN` is held low until well after the supply has ramped and settled, then released — the DR-002 startup ordering `temp_core` will actually see once `temp_por_top` drives it from `RESETn`. Current-pin records, both Overall FAIL: `20261219-222027-9cef910a` (the August netlist) 40/45 PASS and `20261219-223710-33b50139` (the current design) 43/45, same non-physical signature. History, old pin: `20260826-054047-ee63b45`, 42/45. Not a spec claim. |
| `sim/native-device-characterization/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #27: the first characterization of sky130's near-zero-`Vt` ("native") NMOS class this port introduced -- `nfet_05v0_nvt` at the bin `MASSIST` is drawn at (L=25 µm / W=1 µm) and at the next-longest bin (L=8 µm), and `nfet_03v3_nvt` at the weakest bin its menu offers -- over the full 45-point PVT matrix: constant-current Vth and its process/temperature spread, the static current of a device wired exactly like `MASSIST` (gate and drain at VDD, source/bulk at VSS), off-state leakage, and the assist-onset voltage (1 nA / 100 nA) behind `design/por_output_chain.md`'s "begins conducting from the very first millivolt of VDD" claim. The DUTs are bare PDK devices, not this design's cells: the device menu is characterized, not `por_output_chain` as a block, and neither the flavor nor the bin is re-decided. Current-pin record: `20261219-184959-384ceb94`, 45/45 PASS, both spread checks PASS (supersedes `20260909-232337-c7b9b94` at the old pin, same verdict). Not a spec claim. See its `README.md`. |
| `sim/temp-core-startup-solver/` | bespoke `run_solver_sweep.py` (`klt sim` batch fleet) | Issue #86: solver / ramp-rate discrimination of the six `temp-core-startup*` FAILs. Full 45-point PVT matrix per (EN scenario, variant) over `trtol`, `reltol` and supply ramp time, graded with the unchanged `temp-core-startup*` windows plus the rule-4 physicality guards. Current-pin heads: `20261221-040935-0e9f2ebe-ruling-disposition` and `20261221-040936-0e9f2ebe-ruling-disposition`, the same 450 grades: 357 PASS, 92 FAIL (28 of them without the non-physical signature), 1 ungraded; issue points: 3 NOT-REPRODUCED, 2 SOLVER-ARTIFACT, 1 MIXED. History, old pin: `20261010-200708-47b96e5` (supersedes `20261010-100955-292949a`): the six points did not re-land in any variant run — including the EN-high `base` deck control, which resolves the first sweep's deck-difference caveat; other points failed with the same non-physical signature, failing sets move with the setting, physical-branch landings agree to ~1e-9 V, no real failure found. 6 of 10 combos ran in that run (EN-high complete; the four EN-delayed variants refused by the fleet over a ~4.5 h retry window — EN-delayed ramp coverage lives in the superseded record). For an evidence re-qualification, `run --dut-snapshot <record-id>` takes every DUT subcircuit byte-for-byte from a prior record's frozen netlist snapshot, so the circuit is the predecessor's across a PDK re-pin (the record's Netlist provenance line says so and how the committed export differs), and `compare_records.py` states a predecessor-to-successor comparison from committed evidence only. Re-qualified under open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` on that historical DUT by `20261219-205806-3d78c75b` (supersedes `20261010-100955-292949a`) and `20261219-210546-3d78c75b` (supersedes `20261010-200708-47b96e5`), 9 of 10 combos; completed to 10 of 10 by `20261220-061605-7aca1f60` (supersedes `20261219-205806-3d78c75b`) and `20261220-062236-7aca1f60` (supersedes `20261219-210546-3d78c75b`): the EN-delayed `trtol7` combo ran (1/45 PASS, one corner `nonconverged` -- ngspice `timestep_too_small`), and the 13 EN-delayed `reltol2e-4` corners whose full rawfile was too large to convert were graded from a bounded waveform artifact (`run --waveform-vectors`: `options.waveform_vectors` bounds what is exported, not what is solved; the other 32 grades reproduce the earlier job exactly). The eight combos a gap-closing run does not collect are taken from the superseded record's `.json` twin by `record --reuse`, each grade marked `reused_from`. Under the EN-delayed scenario the tightened-tolerance variants chatter (1e5--7e5 rows, loop nodes reversing tens of thousands of times after the EN release); 28 of those failures never settle with in-range nodes and a positive supply current, so they fail the unchanged settling windows without the non-physical signature and are left as needs-a-look. The one ungraded corner, `en-delayed__trtol7 / ff_-40c_2.97v`, was re-run alone on the fleet with `run --corner` (the deck, solver settings and grading unchanged) and recorded inside its combo by `record --reuse`, its other 44 grades kept and marked `reused_from` (`20261220-105549-45a02052`, supersedes `20261220-061605-7aca1f60`; `20261220-105553-45a02052`, supersedes `20261220-062236-7aca1f60`): the engine abort reproduced bit-for-bit (a byte-identical 435 686-row waveform, `timestep_too_small` at 5.5946 ms on `ben#branch`), so the corner stays `nonconverged` and its record carries the engine diagnostic and the waveform's end state. Correction to both successors' fleet-jobs line (append-only records left as published): it lists 10 jobs, but 11 contributed -- `klt-sim-99cad360a7b0` supplied 44 of the 45 `en-delayed__trtol7` grades (inherited via `reused_from`) and the retry job `klt-sim-ff1a3a02f8e4` supplied the other one. Operator ruling `d21-f20` (2026-12-21) accepts 449 of the 450 corner grades with that corner recorded as ungraded (unknown), never as a pass; the disposition sits at the head of both chains, written from committed evidence only by `record_ruling_disposition.py`, a one-time writer since removed (git history, commit `0e9f2ebe`) (`20261221-040935-0e9f2ebe-ruling-disposition`, supersedes `20261220-105549-45a02052`; `20261221-040936-0e9f2ebe-ruling-disposition`, supersedes `20261220-105553-45a02052`): nothing ran, every grade, its `reused_from` and the six issue-point verdicts are carried forward unchanged, `acceptance` stays `partial`, and `compare_records.py` states each pair like-for-like with no grade change. Not a spec claim. |
| `sim/pnp-mismatch/` | bespoke `run_pnp_mismatch.py` | Confirms both `MC_MM_SWITCH=1` (local mismatch) and `MC_PR_SWITCH=1` (global process Monte Carlo) produce non-degenerate samples against this repo's own PNP topology — a single `sky130_fd_pr__pnp_05v5_W3p40L3p40` vs. the real 1-vs-8-parallel array `bias_core`/`temp_core` actually use (not sky130-bandgap's small/large device-size pair, which this design does not have). Current-pin record: `20261113-160939-9211b20a` under this directory, every sigma identical to the August record. |
| `sim/supply-ramp-top/` | bespoke `run_ramp_campaign.py` (`klt sim` batch fleet, one request per ramp rate) | Issue #98: whether the assembled `temp_por_top` (real shared IBIAS node, real RESETn -> `temp_core.EN` feedback, nothing replaced by an ideal source) holds RESETn low from a physical 0 V start and releases it once and only once, across 8 exploratory constant-dVDD/dt ramp rates (500 V/s to 1 MV/s; each primary rate with a half-rate quasi-staticity guard) x the 45-point PVT grid -- 360 points per variant -- graded from full-resolution RESETn/POR_RAW/IBIAS/VDD waveforms by `ramp_checker.py`, never from end points alone. No ratified ramp envelope exists (DR-003 Sec8); the rates and thresholds are exploratory. Current-pin records (#677), each replaying its predecessor's own frozen decks (so all pre-#455): as-drawn `20261220-131121-604b257d`, 214 PASS / 146 FAIL of 360 (history: `20261010-015905-fbd6329`, 213 / 147); every FAIL carries the `nonphysical` flag, so those points are unknown, not demonstrated circuit failures, and on the 214 physical points the release delay is 1.487-4.688 ms. The diagnostic `diag-mn1-l20` variant (a netlist edit, not the committed circuit; retired by #101) is `20261220-132536-6068caca`, 213 / 147. Two follow-up diagnoses re-run single points of that campaign: the 5 kV/s fs/27 C/2.97 V re-assertion is a solver/nonphysical artifact (`20261221-040809-d760cce7-reassert-diagnosis`), and the one cross-record release-delay excursion is traced by a local comparison to the simulator (ngspice-46 to ngspice-47), while the fleet head `20261220-185503-4a72ee99-release-delay-diagnosis` (8 of 18 cells) records its attribution as `unresolved`. No ramp grid exists on the post-#455 design; `ll`/`hh` skew and Monte Carlo are not crossed in. Not a spec claim. The `endpoints` subcommands (issue #616, [DR-013](../spec/decision-records/DR-013-assembled-bench-endpoint-check.md)) add ONE bounded, row-tagged request on a live build of the **current** design -- the 20 DR-003 endpoint combinations at the 100 kV/s primary rate, six checks each declared once per ratified row with `limits` and `spec_row` -- and grade it beside the full-resolution checker: record `20261223-171102-137b59ea-endpoints`, klt applied all 360 bounds, envelope `status: fail` at 15/20 corners (the same five the checker grades nonphysical), cited by signoff items 5 and 8 as that FAIL; `endpoint-solver` / `endpoint-solver-record` hold each suspect endpoint fixed under the re-assertion diagnosis's solver discriminators (record `20261223-184035-b1558fe9-endpoint-solver`: 10 of 20 requests returned, 10 refused for fleet capacity; 1 solver/nonphysical artifact, 4 unresolved). Still not a ramp-rate claim. |
| `sim/temp-core-accuracy-mc/` | bespoke `run_accuracy_mc.py` (`klt sim` batch fleet, `monte_carlo`) | Issue #105: `temp_core` PTAT temperature error in degC under local mismatch (untrimmed and 1-point 27 C trim), per-term attribution (PNP, amp offset, resistor ratio, mirror, other) and all-terms aggregate; 3σ convention and unmeasured terms stated in `experiment.json`. Evidence toward DR-003 `[TBD-1]`, not a spec claim. See its `README.md`. Deck variants: `mirror-degen` (#284, DR-007 item 2, graded by `compare`) and `chop-degen` (#461, DR-007 item 1, graded by `sim/temp-core-chop-offset/`). |
| `sim/temp-core-chop-offset/` | bespoke `run_chop_offset.py` (`klt sim` batch fleet, `monte_carlo`) | Issue #461 (part a of #456): residual input-referred offset of the chopped, degenerated-mirror `temp_core` amplifier (deck variant `chop-degen`) under local mismatch vs DR-007 item 1's unverified <= 0.05 mV design target. Two-phase DC solve on the same mismatch draw per sample (pairing rests on a request/deck identity check; see the record's Correction section) plus a clocked-transient check (tt/3.30 V and the worst static point: ripple, charge injection, cycle-average residual); the larger residual is reported only when both legs are complete (not so for the first record); `none == nominal` phase-matched control on the full 15-corner grid. Supplies the variant and its offset record for #462's all-terms campaign. Not a spec claim; DR-007 untouched. |
| `sim/temp-core-pad-load/` | bespoke `run_pad_load.py` (`klt sim` batch fleet, one request, `corners.params` per load case) | Issue #598: the cost of `temp_core`'s unbuffered PTAT/CTAT pads at the DR-005 proposed loads at one nominal corner (tt / 27 C / 3.3 V) under the `temp-core-startup` supply ramp -- the 1 TΩ / 0 F reference, 1 GΩ and 100 MΩ on each pad, 10 pF and 100 pF on each pad. Settled PTAT fractional change (signed), CTAT's voltage change, each pad's derived source resistance and the current-limited startup lag a capacitive load adds. Every pad-voltage measurement is tagged `spec_row: "sensor-output"` and carries no limit (DR-005 sets none; #599 owns the graded citation); the only limited measurements are the untagged operating-point guards. Evidence only. See its `README.md`. |
| `sim/por-comparator-thresholds/` | bespoke `run_thresholds_campaign.py` (`klt sim` batch fleet) | Issue #102: `por_comparator` VPOR-up / VPOR-down / hysteresis from a quasi-static constant-dVDD/dt up/down VDD sweep (plus a half-rate guard) across {tt,ss,ff,sf,fs} x {-40,27,125 C}, with binding corners and the VPOR-up margin vs the DR-001 2.97 V rail. Ideal-bias and real-`bias_core` variants reported separately, plus a separately-recorded ll/hh passive-skew supplement. 15/15 points per variant clean and rate-consistent. VPOR-up 2.683-2.713 V, VPOR-down 2.535-2.557 V, hysteresis 140-156 mV across both variants; margin vs the 2.97 V rail +257 mV (real bias, ss/27 C); the current-pin replays (`20261220-040429-1384d7c0-ideal-bias`, `20261220-040528-63dfa644-real-bias-core`, #678) give the same figures at this precision, on the pre-#455 circuit. See the campaign `README.md`. Evidence for DR-003 [TBD-2]/[TBD-3]; not a spec claim. |
| `sim/iq-top/` | bespoke `run_iq_campaign.py` (`klt sim` batch fleet) | Issue #107: settled supply current (Iq) of the assembled `temp_por_top` in por-iq (RESETn forced low), iq-total (natural released state, measured directly) and the derived incremental temp-iq over the 45-point PVT grid, with per-sub-cell attribution (attribution only), settling checked per point, and an explicit status for all 45 points per state. Evidence only: no numeric ceiling is proposed (DR-003 TBD-4/5/6). See `sim/iq-top/README.md`. Current-pin records on the October circuit (#679): `20261219-190229-5ef33d12` (grid) and `20261220-051920-5ef33d12-solver-sensitivity`, each cited with its corrections. |
| `sim/brownout-top/` | bespoke `run_brownout_campaign.py` (`klt sim` batch fleet) | Issue #116 (child of #106): as-drawn brown-out of the assembled `temp_por_top` over independent dip floor x hold x falling-slew axes (+ recovery slew, + no-dip control) x the 45-point PVT grid, graded from full-resolution RESETn/POR_RAW/VDD/IBIAS waveforms with an explicit delivered-bias branch current. Exploratory, bounded grid with a declared expansion policy; PASS/FAIL/ERROR/NONPHYSICAL/UNRESOLVED/NOT_COVERED per point. Not a spec claim. Issue #153 adds a declared solver variant (`reltol2e-4`) and a companion re-run of all 21 requests (all 673 default-deck NONPHYSICAL points, plus 272 physical controls), with a per-point default-vs-tightened comparison. The default-deck record stays. The first tightened record (`records/20261011-214916-183a3fc.md`) is a pilot only. Both pilot jobs hit the fleet's 3600 s job limit, so that record grades no tightened point. The two 45-point `reltol2e-4-klu` pilots hit the same limit (`records/20261012-015426-2af9353-klu-pilot-timeout.md`), so per the operator ruling of 2026-12-06 each request is now split into declared smaller jobs at the same tolerance (`tightened_rerun.job_split`). The tightened companion record is `records/20261222-003433-74d42b71.md`: all 108 declared jobs ran on the batch fleet, 945 of 945 points are accounted for (PASS 346, FAIL 0, NONPHYSICAL 597, ERROR 2), and its per-point default-vs-tightened comparison is the evidence of the re-run. That comparison spans two (circuit, solver) pairs: the #455 `bias_core` redesign and the `open_pdks` `f6eeac7` re-pin landed between the source record's submit commit `bcf00bf9` and this run's first submit commit `b8e3aef2`, and the ngspice (46 against 47) and runner `klt` versions differ between the arms, so its per-point deltas are joint effects whose individual causes the record cannot identify. See `sim/brownout-top/README.md`. Current-pin default-deck record (#680): `20261223-105019-c45dd46b`, 279 PASS / 6 FAIL / 660 NONPHYSICAL of 945 on the predecessor's own decks (history: 267 / 5 / 673). |
| `sim/glitch-top/` | bespoke `run_glitch_campaign.py` (`klt sim` batch fleet) | Issue #117 (child of #106): two SEPARATELY reported glitch classes on the assembled `temp_por_top` -- POR_RAW-domain finite-impedance pulse injection (instrumented assembly, disclosed instrument lines, no-injection control) and VDD-level supply glitches (unmodified assembly, no-glitch control) -- over the 45-point PVT grid, graded from full-resolution RESETn/POR_RAW/VDD/IBIAS waveforms with an explicit delivered-bias branch current. Exploratory, bounded grid with a declared expansion policy; PASS/FAIL/ERROR/NONPHYSICAL/UNRESOLVED/NOT_COVERED per point, one record per class. Not a spec claim. See `sim/glitch-top/README.md`. Current-pin records (#681): `20261220-003725-7dd3d970-por_raw_inject` and `20261220-010140-be5276e9-vdd_level`, on the predecessors' own decks; solver dispositions of the moved points in #698's two `-solver-disposition` records. |
| `sim/por-output-chain-deglitch/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #349: the first cell-level record for `por_output_chain` (gap 3's second clause). The unchanged `design/por_output_chain.sym` driven from ideal comparator and bias inputs (1 uA into IBIAS, one POR_RAW PWL: 100 us sub-deglitch pulse, settle, real trip at 2 ms) over the full 45-point PVT matrix, one fleet request. Overall PASS 45/45: release delay 0.624-2.234 ms across corners (tt/27 C/3.3 V 1.204 ms), every release after the trip so the pulse was rejected by stimulus ordering; released/asserted RESETn levels and rail-band physicality guards on TIM/NDG/TRIP/RSTB. Harness-liveness windows only -- **not a spec claim** (no deglitch/pulse-width target exists in `spec/`). Also adds `--wait-for-capacity` (default 600 s) to the corner runner's batch submit path and the netlist-carried `set ng_nomodcheck` the fleet path needs for this cell's native device. See `sim/por-output-chain-deglitch/README.md`. |
| `sim/por-bias-ok-early-assert/` | bespoke `run_early_assert.py` (`klt sim` batch fleet, one deck-list request) | Issue #495: deterministic reproduction of the early `BIAS_OK` assertion / `POR_RAW` release-then-reassert pulse first seen on one ss/-40 C mismatch draw (PR #491, `replay-474`). A DC source in series with the gate of ONE `bias_core` OK-detector device at a time (`XMOL2` or `XMOKA`) in a derived copy of `bias_core.spice` replaces the mismatch seed; real `por_comparator` + `por_output_chain` on a shared IBIAS node (no `temp_core`), quasi-static VDD up/down sweep, nominal process -- the offset is the only variation. Full record `20261123-220630-e2525b25-full` (189 decks, open_pdks `f6eeac7`): 165 clean / 24 pulse, zero-offset controls clean at every point, and RESETn never released inside any pulse window -- the pulse is reachable on the forced-offset axis but absorbed before RESETn wherever it occurs (verdict b); at 100 V/s its ss/-40 C onset needs about -30 to -36 mV (`XMOKA`) or -36 to -60 mV (`XMOL2`), outside the +-9 mV (3 sigma) box. The extended pilot `20261123-220332-a9e549ba-pilot-extended` and two narrower pilots are kept as append-only evidence. `design/` and `spec/` are untouched; not a spec claim. See its `README.md`. |
| `sim/dr003-rows-startup-check/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #605, DR-009: the two rows DR-003 ratified (`spec/target-spec.md`: operating temperature -40...+125 C, supply 2.97-3.63 V) checked by the reading DR-009 proposes -- at each range endpoint the block's shared reference core starts from a physical 0 V cold start and settles on its intended branch. The `bias-core-startup` bench, deck, matrix and windows, unchanged; every measurement declared twice, once per row, with its window as klt `limits` and the row id as `spec_row`, so klt grades it. Current record `20261203-234637-e3587f4a`: envelope `status: pass`, 45/45 corners, 900 of 900 limit checks applied, all 20 corners at the four endpoint combinations (-40/+125 C x 2.97/3.63 V over five process corners) pass; the envelope is preserved under `netlist-snapshots/` and cited by signoff items 5 and 8. **Scoped to `bias_core`**: it does not show `temp_core`, `por_comparator` or `temp_por_top` operating at the endpoints, nor any accuracy or ramp-rate behaviour. |
| `sim/dr003-rows-temp-core-startup-check/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #615, DR-011: the DR-009 endpoint reading applied to the sensor under the EN-tied-high ordering. The `temp-core-startup` bench (`tb_temp_core_startup.sch`), deck, EN timing and eight windows, unchanged and referenced rather than copied; the matrix is the 20 DR-003 endpoints only (5 process x -40/125 C x 2.97/3.63 V); each check is declared once per row (`<check>_row_<row>`), so klt grades it. Current record `20261223-165349-a5fb4721`: envelope `status: fail`, 16/20 corners, 640 of 640 limit checks applied. Four FAILs, all non-physical (rule 4): `tt_-40c_3.63v`, `ff_-40c_3.63v` and `fs_-40c_2.97v` by a negative supply current, `ss_125c_3.63v` by a settled PTAT of -1.91 V -- the E5g values at those corners, digit for digit. None reproduces under the declared control (`sim/dr003-rows-temp-core-startup-control/`, 20/20). The envelope is cited under both rows by signoff items 5 and 8, as a FAIL. Not a spec claim beyond the rows' endpoint reading. |
| `sim/dr003-rows-temp-core-startup-en-delayed-check/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #615, DR-011: the same check under the EN-released-late ordering (the DR-002 ordering the block imposes), on the `temp-core-startup-en-delayed` bench (`tb_temp_core_startup_en_delayed.sch`), deck, EN timing and windows unchanged; the 20 DR-003 endpoints; every check declared once per row. Current record `20261223-165349-a5fb4721`: envelope `status: fail`, 19/20 corners, 640 of 640 limit checks applied. One FAIL, non-physical: `ff_-40c_2.97v` (PTAT 4.705 V, supply current -6.22 mA), the E5h value. It does not reproduce under the declared control (`sim/dr003-rows-temp-core-startup-en-delayed-control/`), which instead FAILs three other endpoints non-physically. Cited under both rows as a FAIL. |
| `sim/dr003-rows-temp-core-startup-control/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #615, DR-011: the declared solver control for the EN-tied-high row campaign -- the same bench, DUT, EN ordering and 20 endpoints under the `ramp2m` variant of `sim/temp-core-startup-solver/` `VARIANTS` (the 100 us supply ramp slowed to 2 ms; integration options unchanged). Untagged on purpose (a changed stimulus is not the row check): the harness grades the eight source windows, physicality guards included. Declared before any result was read, and run on every endpoint rather than a subset picked after the campaign. Current record `20261223-165349-a5fb4721`: 20/20 PASS; the campaign's four FAILs land on the intended branch here, and at the 16 endpoints both PASS, PTAT and supply current agree digit for digit. Diagnostic evidence for `docs/characterization-report.md` (E23); not a spec claim. |
| `sim/dr003-rows-temp-core-startup-en-delayed-control/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #615, DR-011: the declared solver control for the EN-released-late row campaign, as above (`tramp` 2 ms; EN released 2.2 ms to 2.25 ms). Current record `20261223-170347-4d9b793d`: 17/20 PASS, three FAILs all non-physical (`ff_-40c_3.63v`, `ff_125c_3.63v`, `fs_125c_3.63v`, each with a negative supply current) at endpoints the campaign PASSes, while the campaign's one FAIL passes here: the failing set moves with the setting, like for like on the current design. Diagnostic evidence for `docs/characterization-report.md` (E24); not a spec claim. |
| `sim/dr003-rows-por-chain-check/` | `sim/bin/corner-run.py` + `experiment.json` (`klt sim` batch fleet) | Issue #614, DR-012: the same two rows checked through the as-drawn `bias_core` -> `por_comparator` -> `por_output_chain` path on the shared IBIAS node (the `por-bias-ok-early-assert` wiring re-used unchanged, unmodified bias core, no offset), from the `bias-core-startup` cold-start ramp (0 -> VDD over 100 us, `tran 10u 10m uic`, `reltol=1e-4`), at exactly the 20 DR-003 endpoint combinations (5 process × -40/+125 C × 2.97/3.63 V): the manifest's full matrix, not a subset. 21 checks per row, each declared with `limits` and `spec_row` -- DR-009's `bias_core` windows, `por-output-chain-deglitch`'s released-RESETn window and rail-band guards, and transition checks that `POR_RAW` and `RESETn` are released by the circuit's own decisions and held over the last 4 ms. Current record `20261223-174640-91caca65`: envelope `status: pass`, 20/20 corners, 1680 of 1680 limit checks applied; the envelope is preserved under `netlist-snapshots/` and cited by signoff items 5 and 8 beside the `bias_core` envelope. Three untagged, unlimited observations record, ungraded, a `POR_RAW` release-then-reassert pulse at zero offset at 17 of the 20 endpoints (`BIAS_OK` asserts before VREF reaches its window); the output chain absorbed it at every corner. **Scoped to the POR signal path**: it does not show `temp_core` or `temp_por_top` operating at the endpoints, nor any accuracy, hysteresis, glitch-rejection or ramp-rate behaviour. |

These are the first, concrete increment of `spec/porting-plan.md` §4 item 1
(sim-harness port) — infrastructure and harness-liveness evidence, not the
full PVT + mismatch-MC + ramp-rate + brownout testbench matrix `spec/porting-plan.md`
§3 describes, which is later, multi-issue scope across all four leaf cells and
`temp_por_top`.

### Experiments that do not go through the corner runner

`corner-run.py` runs **one deterministic deck per PVT point**. A claim about a
*distribution* — local mismatch, global process Monte Carlo — needs the same
deck resampled N times at a single process point, which is a different axis.
Those experiments ship a bespoke run script next to their testbench instead of
an `experiment.json` (`sim/pnp-mismatch/run_pnp_mismatch.py` and
`sim/bias-core-op-branch/run_op_branch.py` today — the second one's extra axis
is *numerical settings*, not samples: the same deck re-solved under a different
linear solver / continuation method, which a PVT manifest has no way to
express). Such a script still has to behave like the harness:

- **submit its grid, never launch one.** Every grid is one `klt sim` request to
  the Spot batch fleet (`--backend batch`, `--wait-for-capacity 600` — one flag
  name on every runner, declared once in `sim_common.add_capacity_wait_arg()`
  and defaulting to the host rule's 600 s, so a Spot capacity refusal is waited
  out rather than failing the submit; `--wait-for-capacity 0` opts back into
  failing fast, and `--capacity-wait` survives as a hidden alias); a bespoke
  runner never launches `ngspice -b` over a grid itself and never falls back to
  a local grid when the fleet refuses — a refusal is recorded and the run ends
  without a record. Both bespoke runners submit a **deck-list (`decks[]`)**
  request rather than a corner request, because a script that renders its own
  decks and mints its own evidence from the raw logs needs klt as *transport*,
  not as corner engine: `decks[]` ships each deck byte-for-byte and returns its
  raw stdout/stderr, so the artifact stays the one the harness mints (issue
  #319; klayout-tools #2804). A point's `.spiceinit` rides along as a
  `decks[].inputs[]` entry — the fleet runner ignores `options.ngspice_init`, so
  that is how a solver choice or a Monte Carlo seed reaches the engine, and each
  runner re-derives the setting from the run's own log so a dropped one fails
  the record instead of being recorded as a setting nobody ran. A **single**
  point may still run locally, as a `--probe` debug check that writes no record;
- reuse `sim/bin/corner-run.py`'s PDK resolution and **pin enforcement**
  (import it via `sim_common.load_corner_run()`; don't re-implement it), so a
  record is reproducible the same way;
- mint the same `<record-id>`, refuse to overwrite anything under
  `sim/<slug>/`, and write **both** the `.md` and the `.json` twin;
- commit the netlist snapshot and one raw log per ngspice invocation, with the
  exact deck embedded in the log;
- carry a **control point that must fail if the mechanism under test is not
  actually active** (`sim/pnp-mismatch/` re-runs its deck on the plain `tt`
  section with both `MC_MM_SWITCH` and `MC_PR_SWITCH` off, where every sigma
  must come back ~0). A Monte Carlo harness that silently sampled nothing
  would otherwise produce a plausible record.
  `sim/bias-core-op-branch/` carries the same kind of guard for a
  non-statistical mechanism: an `artifact_reproduced[…]` check that re-derives
  the exact off-branch `VREF` values `sim/bias-core-smoke/`'s record reports
  (so a run that stopped exercising the artifact fails loudly instead of
  quietly reporting "all good"), plus a determinism control that re-runs one
  deck unchanged, so a branch difference between two numerical variants cannot
  be dismissed as run-to-run noise.

### Runner options

| Flag | Effect |
|---|---|
| `--print-env` | print PDK env exports and exit |
| `--process tt,ss` / `--temp 27` / `--supply 3.3` | override a matrix axis (marks the run a subset) |
| `--quick` | run the manifest's `quick_subset` only |
| `--subset-reason "…"` | **required** for any subset; recorded verbatim |
| `--supersedes <record-id>` | record which prior record this replaces |
| `--author`, `--timeout` | record author (default `git config user.email`), per-corner simulation timeout |
| `--backend auto\|batch\|local` | `auto` (default): a full or multi-point selection is submitted to the fleet as one `klt sim --backend batch` request per sweep; a single selected point and `--quick` run through `klt sim --backend local`, one request per point. `batch` forces the fleet. `local` accepts a single point or `--quick` only: a local grid exits before launching a simulator, with the command to run it on the fleet. Both backends share one request builder and one grader; a failed submit is quoted verbatim, never retried locally |
| `--wait-for-capacity SECONDS` | fleet submits wait out capacity refusals (default 600) |
| `--allow-pdk-mismatch` | run against a non-pinned PDK; the record flags it |
| `--dry-run` | netlist, print the corner list and the `klt sim` request(s) it would run; submit nothing, write no record under `sim/<slug>/` |

Examples:

```bash
python3 sim/bin/corner-run.py sim/bias-core-startup                    # full grid -> fleet
python3 sim/bin/corner-run.py sim/bias-core-startup --process tt --temp 27 --supply 3.3 \
    --subset-reason "one-point debug probe"                              # single point -> local klt
python3 sim/bin/corner-run.py sim/bias-core-startup --quick \
    --subset-reason "harness liveness check"                             # quick_subset points -> local klt
python3 sim/bin/corner-run.py sim/bias-core-startup --dry-run           # show the requests only
```

Manifest keys the request builder reads from `deck`: `analyses` (real
analyses; a `let name = expr` entry is a helper that is inlined into every
measurement expression that uses it), `supply_source` (the DC source klt
alters per supply, default `v1`) or `supply_param` (a `.param` the testbench's
PWL stimulus reads, for startup ramps: one parameter row per supply). A
measurement may carry `"analysis": N` to say which of several real analyses
produces it (two `dc` sweeps are two requests, joined by process, temperature
and supply before grading; a missing sweep result fails that corner). Each
measurement is sent to klt as `meas_<name>` so it cannot replace a circuit node
vector of the same name.

A measurement may also carry `"spec_row": "<row id>"` (DR-009). It then reaches
klt with its `min`/`max` as `limits` and the row id as `spec_row`, so **klt**
grades it, `klt signoff` credits the row from the envelope, and the run
preserves that envelope in the tree (see "New evidence goes to the artifact
store"). A tag without a bound is refused: a row is credited only from a
passing tagged measurement that carries a limit. klt's `spec_row` is
single-valued, so a check that grades two rows is declared twice, once per row.
Such a campaign is one request per record (`--quick` and multi-sweep decks are
refused). Without a `spec_row` the request is what it always was -- name,
expression, optional unit -- and this harness grades the value.

Exit status: `0` all checks passed, `2` a record was written but something
failed, `1` harness/setup error (no record written).

---

## Writing a new experiment

1. `mkdir -p sim/<slug>/{testbench,netlist-snapshots,corners,records}`
2. Draw the testbench in xschem (`--rcfile sim/xschemrc`). Leave out the
   corner include, `.temp`, the numeric supply (use `'vsup'`) and any
   `.control` block — the runner owns those. Name the nets you intend to
   measure; connectivity by `lab_pin` label is fine. `design/*.sym` cells
   resolve by their repo-relative name (`sim/xschemrc` puts `design/` on the
   symbol search path).
3. Write `sim/<slug>/experiment.json` (see `sim/bias-core-smoke/experiment.json`
   for a worked example). Process-corner names must appear in `sim/pdk.json`
   `process_corners` (`tt`, `ss`, `ff`, `sf`, `fs`, `ll`, `hh` — the last two
   are the resistor/cap-skew axis, orthogonal to the MOS/BJT corners; `*_mm`
   mismatch and `mc` global-process sections also exist in the library and are
   used by bespoke scripts, not by `corner-run.py`'s own manifest validation).
4. Run it: `python3 sim/bin/corner-run.py sim/<slug>`
5. Commit the produced record, netlist snapshot, and the artifact manifest and
   summary under `manifests/artifacts/` (see "New evidence goes to the
   artifact store" below). The per-corner logs of a new run are not committed.
   (The root `.gitignore` still un-ignores `sim/*/corners/**/*.log` so the
   already-committed history stays tracked.)

## `bias-core-smoke` — the harness's own testbench

`sim/bias-core-smoke/` is not a spec claim. It instantiates
`design/bias_core.sym` on a supply and reads its untrimmed DC operating point
open-circuit. `VREF`, `IBIAS`, `BIAS_OK` and the supply current are all
process/temperature-dependent, so this experiment proves the PDK models load,
`klt netlist` (headless xschem) netlists this repo's own `design/` sources, ngspice parses
the deck, and the corner/temperature/supply knobs actually reach the
simulator (asserted by the `vref` spread check, not just eyeballed).

Its own first committed record is `overall: FAIL` — 43/45 corners pass, and the
two that don't (`tt_27c_2.97v`, `tt_27c_3.63v`) report `VREF` railed near `VDD`
and a *negative* milliamp supply current. [Issue
#19](https://github.com/2AMLogic/sky130-temp-por/issues/19) investigated those
two points; `sim/bias-core-op-branch/` is the answer, and it is **not** a second
stable state of `bias_core`: every off-branch `.op` point measured there is
non-physical (the supply *sinking* milliamps from a passive network, internal
nodes hundreds of millions of volts outside the rails), the off-branch supply
points are isolated single-step islands rather than a contiguous region, and
they move — or vanish entirely — when only the linear solver or the
continuation method changes. What the record actually caught is that **a cold
`.op` is not a sound branch-selection method for a self-biased cell**: the deck
has no initial state, so which branch ngspice reports is chosen by its own
convergence-aid continuation. `sim/bias-core-startup/` is the method that *can*
make a branch claim (ramp the supply from 0 V and integrate forward), and it
reaches the intended branch at all 45 PVT points.

The FAILing record is kept as-is, not edited or re-run to force a PASS — `sim/`
is append-only evidence, and a FAIL a full PVT sweep actually found is exactly
the kind of result CLAUDE.md's "verification is the product" instruction exists
to surface. It is still doing its job as the harness bring-up check it was
written to be; it is simply not evidence about `bias_core`'s startup, and the
two later experiments say so with their own testbenches rather than by editing
it.

## Branch selection: how to characterize a self-biased cell here

Every cell in this block with a ΔVBE loop (`bias_core`, `temp_core`) has, by
construction, at least two mathematical solutions to its DC network
equations: the intended one and the degenerate zero-current one its on-die kick
circuit exists to break out of. Issue #19 established the house rules for
simulating that class of cell — the first four are conclusions from
`sim/bias-core-op-branch/`'s own measurements, not received wisdom; the sixth
is what issue #22 found extending the method to `temp_core`:

1. **A cold `.op` cannot make a branch claim.** It has no initial state, so the
   branch it lands on is chosen by ngspice's convergence-aid continuation (gmin
   stepping, source stepping) rather than by the circuit. Change the linear
   solver and the answer can change with it.
2. **Use a supply ramp from 0 V (`tran … uic`) when the claim is about which
   branch the cell reaches.** That is a physical power-up: it starts from the
   all-zero state the silicon starts from and integrates the cell's own
   trajectory forward. `sim/bias-core-startup/` is the worked example.
3. **A `.nodeset` seed is a convenience, not a substitute.** Measured on the
   two flagged corners, seeding recovered one of the two; disabling gmin
   stepping recovered both. If you use a seeded `.op` because it is cheap,
   report the result as "the solver found the seeded branch", not as "the
   circuit selects this branch".
4. **Guard every operating-point measurement with a physicality check.** Two
   cheap ones catch this whole failure class: the supply current must be
   *positive* (a passive network cannot deliver power into its only source),
   and every node must sit inside the rails plus about a volt. A settle flag
   is *not* such a guard — in the artifact points here `BIAS_OK` read
   rail-high, and `IBIAS` sat at compliance, in a "solution" the circuit
   cannot occupy.
5. **A transient is not automatically safe either — tighten `reltol`.** The
   first run of `sim/bias-core-startup/` (record `20260825-235846-f4f73a5`,
   kept and superseded, not deleted) used ngspice's default `reltol=1e-3` and
   came back 43/45: two corners ended their ramp reporting a *negative*
   settled supply current, i.e. the same impossible state, with no warning in
   the log. Re-running those two decks with nothing changed but
   `.option reltol=1e-4` puts both on the intended branch. A ~1 µA cell whose
   ΔVBE nodes can excursion to 10⁸ V is simply not safely converged at the
   default relative tolerance — so that option is part of the experiment's
   deck, and rule 4's guard is what caught the need for it.
6. **Tightening `reltol` is not guaranteed to be monotonic on a larger,
   stiffer circuit — the guards, not the tolerance, are the actual defense.**
   `sim/temp-core-startup/` co-instantiates `temp_core` with `bias_core`
   (`temp_core` needs `bias_core`'s active `IBIAS` drive, DR-010), a
   larger and stiffer cold-start transient than `bias_core` alone.
   `reltol=1e-4` there is computationally intractable (a single corner did
   not finish a 10 ms window in over 100 s); a partial tightening
   (`reltol=2e-4`) fixed the three corners it was hand-checked against but,
   run across the *whole* 45-point matrix, moved the failure to a different,
   larger, non-overlapping set of six corners — rule 1's "change the solver,
   the answer changes" restated for transient integration control instead of
   a cold `.op`'s continuation. `sim/temp-core-startup/`'s own manifest
   therefore keeps ngspice's unmodified default `reltol=1e-3` (paired with
   `method=gear`/`trtol=50`, needed purely for wall-clock tractability, not
   for branch selection) and leans entirely on rule 4's guards to catch
   whichever corners the solver's own continuation mis-lands on for that
   exact deck — which they do, every time, by the same non-physical
   signature (negative supply current, or a node railed outside the rails)
   as `bias_core`'s own artifact. See `design/temp_core.md` and
   `sim/temp-core-startup/experiment.json`'s own `notes` for the full
   investigation.
