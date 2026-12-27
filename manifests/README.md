# manifests

The `klt signoff` block manifest for this canary, and the committed
tier-verdict report it renders. This is the **verdict of record** for the
block's gap to **T1 sim-validated / bronze** on the klayout-tools
design-evidence ladder — the machine-graded replacement for the
hand-maintained checklist that used to live in the gap-to-T1 tracker issue
(#4), which now points here.

## Files

- `sky130-temp-por.json` — the **block manifest**. `klt signoff --manifest`
  reads it; the fleet roll-up (2AMLogic/2am#956) consumes exactly this
  file to grade this block's row fleet-wide.
- `signoff-report.json` — the **committed evidence record**:
  the full `klt signoff --manifest sky130-temp-por.json --format json`
  tier-verdict report as of the last re-render. CI re-runs the command and
  byte-compares against this file (see below), so a manifest citing an
  artifact that has since changed fails instead of silently rotting.

## Artifact manifests (`manifests/artifacts/`)

`manifests/artifacts/<slug>-<record-id>.manifest.json` and `.summary.md` are the
committed half of every new simulation run: the raw logs, traces and fleet
reports live in the fleet artifact store, and the manifest lists them as
`artifact:<key>` URIs with a size and sha256 each. Manifests are public-safe (no
bucket, account or broker URL, and no storage-scheme URI; CI greps for them). They are written only by `sim/bin/evidence_store.py`, which fails
closed: with no `$KLT_ARTIFACT_BROKER`, no `klt artifact put`/`verify`, or an
unreachable broker, the run exits nonzero and nothing is committed. They are
append-only like the rest of the evidence, and
`.github/scripts/check_artifact_manifests.py` checks them in CI. The other half
of the rule is enforced too: `.github/scripts/check_records_append_only.py`
fails a change that *adds* any file under `sim/*/corners/`, so a runner cannot
quietly commit raw bytes instead of storing them. Verify one from
a fleet worker with `klt artifact verify <manifest>`. They are separate from
the signoff report and attestations below. Flow and rationale: `sim/README.md`,
"New evidence goes to the artifact store".

## Attestation inventories (items 1, 8, 9, 10)

`manifests/inventories/item-{1,8,9,10}.json` are `klt signoff --attest`
inventories (schema in klayout-tools `docs/cli/signoff.md` → "Attesting items
1, 8, 9 and 10"). Items 1, 9 and 10 have passing envelopes; item 8 does not
yet (see "Item 8 inventory" below). Regenerate a passing envelope after
changing anything it lists (a whitespace edit changes a hash):

```sh
klt signoff --attest 10 --inventory manifests/inventories/item-10.json \
  -o manifests/attestations/item-10.json
```

then cite its `provenance.input.content_hash` in the manifest and re-render
the report. Item 10's inventory lists `.github/workflows/signoff-manifest.yml`,
so that workflow is self-hashed: make every workflow edit first, regenerate
the item-10 envelope last, and confirm `--check` returns `match` before the
final commit. `-o` writes only a passing envelope.

A command spec may carry `"local_only": true` (item 1's five `derived[].check`
entries and item 9's `cold_start` do, because they need xschem and the sky130
PDK). The field is an *inventory* field, not a CLI flag, so it does not appear
in `klt signoff --help`. It changes nothing about which files are hashed: a
re-attestation (`-o`) runs the command as usual, and a `--check` skips it on
**every** host — not only one lacking the toolchain — reporting
`[SKIP] … (local_only, not run; committed outcome: …)` and carrying the
attest-time outcome into `fresh_status`, so a committed failure still fails the
gate. Marking a command `local_only` therefore makes `--check` runnable
unconditionally in CI; it never makes a skipped command look like a passing
one. See "CI: freshness is enforced, not remembered" below.

### The pinned `klt` build

Every `klt signoff` command in this file — regenerating an envelope, running a
`--check`, rendering the report — runs on the build CI installs, so that an
envelope re-attested locally records the `provenance.klt_version` CI checks
against and is the one CI reproduces. The pin is an immutable Git revision,
not a release (since #399). Install it into a throwaway virtual environment and
**activate it in the shell you run these commands from**; every bare `klt` in
this file means that one, not whatever the host has on `PATH`:

```sh
python3 -m venv /tmp/klt-pinned
. /tmp/klt-pinned/bin/activate
pip install "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@5e4add8f2ab827dde5bb4a1720eda739206bbd9e"
klt --version
# klt 0.10.14.dev1019+g5e4add8f2ab8
```

A new shell starts without the activation, so run the `.` line again there.

`signoff-manifest.yml` pip-installs the same spec and asserts that version
string; `pip` and `uvx` both install it as `0.10.14.dev1019+g5e4add8f2ab8`
(each minted one side of the scratch merge below, and the two judgment
envelopes came out byte-identical). `5e4add8f` is the merge of
klayout-tools#10938, which added the per-file record format item 9 uses
(klayout-tools#5945); the newest release, `v0.10.13`, predates it. The pin
bump is therefore part of the migration and not incidental: at `0.10.13`,
which has no `--records`, the migrated item 9 grades `unmet` /
`unrecognized_envelope` and `t1_met_count` falls to 6. Item 9's inventory
records the version under `pins.tools.klt`; under any other build its
`pin klt` check fails and `-o` writes nothing. Bumping the pin is one PR:
change the revision in the workflow, set `pins.tools.klt` to the new build's
`klt --version`, re-attest item 9 with `--records`, re-pin item 9 in the
manifest, re-attest item 10 for the workflow edit, and re-render. Move to a
release as soon as one contains `5e4add8f`. Items 1 and 10 keep classic
envelopes; re-attest them on the pinned build too, so `provenance.klt_version`
matches and `--check` reports `build_drift: current` — a mismatch there is
report-only, never a failure.

### Item 9: per-file records that Git can merge (#399)

Item 9's evidence is two files. `manifests/attestations/item-9.json` is a
**judgment envelope** (`"kind": "generic-records"`): it records the cold
start's outcome, one `dependency_binding` check per inventoried testbench and
the PDK and tool pins, and it pins the inventory and names the records file.
It carries **no counts and no per-file hashes**. Those live in
`manifests/attestations/item-9.records`: one line per covered file —
`{"path", "role", "sha256"}` — sorted by path with a blank line between
entries, under a first line naming the inventory. The format is klayout-tools'
`--records` (klayout-tools#5945, "Record format" in `docs/cli/signoff.md`).

Why: the classic envelope carried each covered file's `content_hash` inside
one positional `checks[]` array, so any two PRs that each edited a covered
file — different files included — both rewrote that array and conflicted in
`item-9.json` (PR #357 hit it four times), while the edited sources themselves
auto-merged. Neither side's hash is right for the merged tree, and a
hand resolution can silently drop hashes the other side renewed. In record
format a PR that edits one covered file rewrites exactly that file's line,
and the blank separator keeps neighbouring renewals off adjacent lines, so
Git merges them.

**After editing a covered file**, with the pinned build, from the repository
root:

```sh
klt signoff --attest 9 --inventory manifests/inventories/item-9.json \
  --records manifests/attestations/item-9.records -o manifests/attestations/item-9.json
git add manifests/attestations/item-9.records manifests/attestations/item-9.json
klt signoff --manifest manifests/sky130-temp-por.json --format json \
  > manifests/signoff-report.json
git add manifests/signoff-report.json
```

The re-attestation runs the cold start (it needs xschem and the PDK) and
writes only a passing pair. The grader reads the records file's contents from
the working tree, but requires its path to be tracked in the Git index: a
records file never added (or removed with `git rm --cached`) grades item 9
`unmet` / `unverifiable_provenance` (`records_unreadable`). The `git add`
before the render covers that; a modification to an already tracked records
file is read whether or not it is staged. Nothing else moves: the judgment envelope and the
manifest's `content_hash` (the inventory's own hash) stay byte-identical, so
there is nothing to re-pin and the envelope does not appear in the diff. The
report changes one line, that member's `content_hash` under item 9's
`artifact_binding.members`.

**What still conflicts.** Two PRs that renew the *same* line (both edit the
same covered file); a change to the covered set (a file added, removed or
renamed in the inventory moves the envelope's `attestation.covered` list and
the inventory's hash, so the manifest pin moves too); the inventory itself;
or a pair minted on different `klt` or KLayout builds (`provenance.klt_version`
and `klayout_version` are envelope lines). That is the gate working, not a
defect of the format. Resolve a conflicted source file as usual, then never
hand-merge the evidence: regenerate on the merged tree, with the pinned build,

```sh
klt signoff --attest 9 --inventory manifests/inventories/item-9.json \
  --records manifests/attestations/item-9.records -o manifests/attestations/item-9.json
git add manifests/attestations/item-9.records manifests/attestations/item-9.json
# If the inventory changed: now copy the new envelope's
# provenance.input.content_hash into evidence["9"].content_hash in
# manifests/sky130-temp-por.json, before rendering.
python3 -c 'import json; print(json.load(open("manifests/attestations/item-9.json"))["provenance"]["input"]["content_hash"])'
klt signoff --manifest manifests/sky130-temp-por.json --format json \
  > manifests/signoff-report.json
git add manifests/sky130-temp-por.json manifests/signoff-report.json
klt signoff --attest 9 --inventory manifests/inventories/item-9.json \
  --check manifests/attestations/item-9.json
python3 manifests/check-citations.py
python3 -c 'import json; r=json.load(open("manifests/signoff-report.json")); print([(i["status"], i.get("reason")) for i in r["items"] if i["id"] == 9], r["t1_met_count"])'
```

and commit only once `--check` prints `status: match`, `check-citations.py`
exits `0` and the last command shows item 9 `met` (with `t1_met_count` at or
above the floor CI enforces). `--check` alone is not enough: it does not read
the manifest, so it prints `match` with a stale pin while the report grades
item 9 `unmet` / `stale_evidence` and `check-citations.py` says `MISPINNED`.
At the pinned
build `--records` and `-o` rewrite a records file or envelope that still
carries conflict markers; if a build refuses (`exit 1`, nothing written),
take one side first (`git checkout --ours -- manifests/attestations/item-9.records
manifests/signoff-report.json`) and rerun. `klt signoff --bound-by <path>…`
names every inventory that binds a path, before the edit is made.

**Measured on the migration commit (2026-12-27).** Two scratch branches each
edited a different existing member (`sim/brownout-top/experiment.json`,
`sim/brownout-top/run_brownout_campaign.py`, neighbouring entries in the
sorted records file) and renewed, one through `uvx`
and one through a `pip` venv. Each changed one line of the records file and
one line of the report; the judgment envelope and the manifest were
byte-identical on both sides. A plain `git merge` auto-merged the records file
and the report without a conflict; on the merged tree `--check` returned
`match`, a fresh render byte-matched, and `t1_met_count` stayed 7. Replaying
the parents of the three merges that had conflicted on the classic envelope
(`65e86c65`, `cb9f737a`, `f6fcd351`) with `git merge-tree` still reproduces
`CONFLICT (content)` in `item-9.json`, so the format, not those PRs, was the
cause. Negative controls, each staged so the grader sees it:

| Change | `--check` item 9 | `klt signoff --manifest` grades item 9 |
|---|---|---|
| A covered file edited, its line not renewed | exit `3`, `drifted` (`records.<path>.sha256`) | `unmet` / `stale_evidence`, `t1_met_count` 6 |
| A line's digest altered by hand | exit `3`, `drifted` | `unmet` / `stale_evidence`, `t1_met_count` 6 |
| A covered member's line deleted, file left present | exit `3`, `drifted` (the missing line) | `unmet` / `unverifiable_provenance` (`records_incomplete`), `t1_met_count` 6 |
| Records file on disk but path not in the index | `match` (it reads the working tree) | `unmet` / `unverifiable_provenance` (`records_unreadable`), `t1_met_count` 6 |

Each `t1_met_count` 6 is under the committed floor of 7, so CI fails on the
byte-compare and the floor even where `--check` alone would not. Two
branches that renewed the *same* member's line (editing different lines of
the file, which auto-merged) conflicted in the records file and the report;
the regeneration above settled it — `match`, byte-matched, 7 met — while
keeping one side's line instead drifted and graded `stale_evidence`.

Items 1 and 10 keep their classic single envelopes; item 10 lists four files
and rarely collides. The upstream conflict resolver and the fleet-wide
migration command are klayout-tools#5946 and #5947.

### Item 8 inventory (committed; its attestation fails on purpose)

`manifests/inventories/item-8.json` maps `docs/characterization-report.md`
to the committed `klt` envelopes its verdict rests on: one `spec_rows` entry
per target-spec row, each row's `citations`, and one `envelope_checks`
freshness command per cited envelope (#459). `spec_rows` is the union of the
row ids the manifest declares for items 5 and 6, each once, in README table
order; a row neither item covers stays declared and fails its `citation`
check rather than disappearing. **No envelope is committed for it and the
manifest does not cite item 8**: `klt signoff --attest 8` exits `3`
(`status: fail`) and writes nothing, and a failing envelope could not be
`--check`ed in CI, so neither the citation nor the CI step exists until the
attestation passes. Re-run it from the repository root with the pinned build
(see "The pinned `klt` build" above):

```sh
uvx --from "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@5e4add8f2ab827dde5bb4a1720eda739206bbd9e" \
  klt signoff --attest 8 --inventory manifests/inventories/item-8.json --format json
```

**Run of record (2026-12-23, `klt 0.9.2`, inventory
`sha256:3e0fc8f8…566f`): exit `3`, 35/39 checks passed.** 1/1 `report`
present, 15/15 cited envelopes present, 15/15 `envelope_checks` commands exit
`0`, 4/8 rows cited. At the pinned build (`0.10.14.dev1019+g5e4add8f2ab8`,
same inventory, 2026-12-27) it is exit `3`, 50/54: the same four rows fail
their `citation` checks, and the 15 extra passing checks are this build's
per-envelope `envelope` checks. The four failing checks are all `citation`
checks, one
per uncited row, each with the issue that owns closing it:

| Failing row | Why no envelope is cited | Owner |
|---|---|---|
| `iq` | The `iq-top` `klt sim` reports carry only trailing-window liveness observations, not Iq; 17/45 `iq-total` points are non-physical; DR-006 is `proposed` and no ceremony is tracked | #606 |
| `temperature-error` | The accuracy Monte Carlo is a harness record; the like-for-like report waits on the DR-007 variant campaign | #462 (blocked by #461) |
| `sensor-output` | The pad-load measurements (E18) are informational and unlimited; no `klt` envelope is in-tree | #599 (needs the DR-005 release, #137) |
| `por-hysteresis` | No committed DR proposes a limit (DR-004 §3b); hysteresis is harness-extracted after the run | #137 |

`por-thresholds` cites the real-bias-core primary comparator sweep and the
item-6 `klt yield` report; `supply-ramp` cites the eight as-drawn ramp-rate
envelopes; `operating-temperature` and `supply` cite the
`dr003-rows-startup-check` envelope (#605,
[DR-009](../spec/decision-records/DR-009-operating-range-row-check.md)) and
the two `dr003-rows-temp-core-startup{,-en-delayed}-check` envelopes (#615,
[DR-011](../spec/decision-records/DR-011-sensor-operating-range-row-check.md))
and the assembled-bench endpoint envelope of `supply-ramp-top` (#616,
[DR-013](../spec/decision-records/DR-013-assembled-bench-endpoint-check.md))
— exactly the envelopes the manifest cites for items 5 and 6, so item 8 and the
graded rows never disagree about which envelope backs a row. The comparator
and ramp envelopes are observation-only: the thresholds and ramp verdicts are
extracted from their waveforms by the harness, so a citation of those binds
the report to the run, not to a limit check. The `dr003-rows-startup-check`
envelope is the first one klt graded itself: its request declares every
measurement for one of the two rows with `limits` and `spec_row` (the
`bias-core-startup` windows, unchanged), the envelope is `status: pass` at
45/45 corners with 900 of 900 limit checks applied, and it is preserved in
the tree at
`sim/dr003-rows-startup-check/netlist-snapshots/20261203-234637-e3587f4a/batch/klt-report.json`
with the request and the netlist it was produced from. A FAIL recorded by a
future envelope is cited as such, never withheld.

**Two of those envelopes are FAILs, cited as FAILs (#615, DR-011).** The
sensor's row campaigns grade the same way — every check declared once per row
with its `temp-core-startup*` window, unchanged — and both are `status: fail`:
`dr003-rows-temp-core-startup-check` (EN tied high) passes 16 of its 20
endpoint corners, `dr003-rows-temp-core-startup-en-delayed-check` (EN released
after the supply is up) 19 of 20, with 640 of 640 limit checks applied in each
and every FAIL non-physical (a negative supply current, or a settled PTAT
outside the rails). They are preserved under
`sim/dr003-rows-temp-core-startup{,-en-delayed}-check/netlist-snapshots/20261223-165349-a5fb4721/batch/`.
In the rendered report each is an item 5 citation graded `unmet` /
`check_failed` and named in `detail.failed_citations`, beside the nine
`no_limits_checked` ones; the DR-009 citation stays `met`, both rows stay
`derived`, and `t1_met_count` does not move. Under each campaign's declared
solver control (`sim/dr003-rows-temp-core-startup{,-en-delayed}-control/`,
untagged, harness-graded, not cited here) no campaign FAIL recurs and no FAIL
is physical, so none is a design-iteration issue; the per-point disposition is
in the characterization report (E21 to E24).

A further DR-003 envelope is cited for both rows: `dr003-rows-por-chain-check`
(#614, [DR-012](../spec/decision-records/DR-012-por-chain-cold-start-row-check.md)), the `bias_core` -> `por_comparator` ->
`por_output_chain` path cold-started at the 20 endpoints only. It declares 21
checks per row with `limits` and `spec_row`, is `status: pass` at 20/20 corners
with 1680 of 1680 limit checks applied, and is graded `met` for both rows. It
is preserved in the tree at
`sim/dr003-rows-por-chain-check/netlist-snapshots/20261223-174640-91caca65/batch/klt-report.json`
with its request and netlist. Its three untagged observations carry no limit,
so klt grades nothing of them; they record a `POR_RAW` release-then-reassert
pulse at zero offset at 17 of the 20 endpoints, absorbed by the output chain
(`RESETn` released inside the window and held at every corner).

**Freshness of the cited envelopes, and its blind spot.** The `klt yield`
report's command is the repo's record → sample set → report consistency test
(`python3 -I manifests/yield/test_build_por_thresholds_vup_yield.py`,
stdlib only). For each of the five DR-003 envelopes,
`manifests/check-sim-netlist.py` compares the SHA-256 of the adjacent
`netlist.spice` to the report's `provenance.input.content_hash`. Editing or
removing a snapshot fails that envelope's freshness check, shared by both
rows. For the nine older `klt sim` envelopes
the inventory names
`python3 manifests/check-citations.py manifests/sky130-temp-por.json`, the
citation gate CI already runs, because at `klt 0.9.2`, the build of the run
of record, neither
`klt sim` nor `klt yield` has a `--check` mode — `klt sim --check` first
ships after 0.9.2 (klayout-tools#5821) — and even that check re-hashes the
recorded `netlist_closure` path, which here is a
gitignored `sim/build/` path absent from a clean checkout (on `klt
0.10.1.dev84` it reports `drifted` / `indeterminate`, "closure file not
found"), so the pinned build does not change the choice. `check-citations.py` therefore confirms each sim envelope is
readable exactly as the manifest cites it and that every recorded artifact
hash and manifest pin is fresh; **it re-hashes nothing inside a `klt sim`
envelope.** The committed netlist snapshot for each of those nine reports
(`sim/<experiment>/netlist-snapshots/<run>/<variant>_<rate>.spice`) does hash
to the envelope's recorded `provenance.input.content_hash` — 9/9 verified by
hand on 2026-12-03 — but no committed command checks that pairing; the
verb-native fix is klayout-tools#8865. At 0.9.2 an
owned gap cannot be declared in the inventory either (`uncited_rows`,
klayout-tools#5856, landed after 0.9.2 and is refused as an unknown field at
0.9.2), so the four rows fail `citation` outright.

When a row gains an envelope: add it under that row in `citations` and to
`envelope_checks`, re-run the command above, and only on exit `0` write
`-o manifests/attestations/item-8.json`, cite it as item 8 with its
`provenance.input.content_hash`, re-render the report, raise `T1_MET_FLOOR`,
and add the `--attest 8 ... --check` step to `signoff-manifest.yml` beside
the existing ones (re-attesting item 10 last).

## Yield evidence (item 6, `manifests/yield/`)

`klt signoff` accepts only a `klt yield` JSON report for item 6, and a
report is only citable if it and the sample set it names are committed. No
simulation is run for one: each report under `manifests/yield/` is derived
from a committed, append-only Monte Carlo record under `sim/`, so the chain
record → sample set → report is reproducible from the tree.

- `build_por_thresholds_vup_samples.py` — stdlib-only builder that turns the
  real-bias-core mismatch-MC record into the `klt yield` sample-set document
  (one measurement per corner, the valid `vup` draws in volts, the limit a
  committed decision record states, and a `provenance` block carrying the
  campaign's seeds). `--check` rebuilds in memory and exits non-zero if the
  committed sample set differs.
- `por-thresholds-vup-a21a8ca0/` — one directory per report, named by row
  and source record: `samples.json` (the sample set), `report.json` (the
  `klt yield` output the manifest cites) and a `README.md` recording the
  campaign id, seeds, corners, valid and excluded counts, the provisional
  decision record the limit comes from, the exact `klt yield` command and
  what the report does not claim.
- `test_build_por_thresholds_vup_samples.py` — pins the three artifacts to
  each other (the sample set rebuilds byte-for-byte from the record; the
  report agrees with the record on every count and with the builder on the
  limit; no `target_yield` appears). It reads the committed report and does
  not run `klt`.
- `build_por_thresholds_vup_yield.py` — the same derivation for the issue
  #749 successor campaign (the pre-registered plan is
  `sim/por-comparator-thresholds/plans/20261221-issue-749-yield-campaign.md`):
  one measurement per corner with its valid `vup` draws, the excluded draws
  as `failed_unmeasurable`, and the corner's known-bad control population
  (the record's `control.corners`) as the measurement's `negative_control`,
  never pooled into the nominal samples. Its `provenance` carries both
  populations' seeds, the planned-against-returned draw accounting of every
  corner and the worker PDK stamps. `--check` as above.
- `por-thresholds-vup-999676dc/` — the successor report: `samples.json`,
  `report.json` and a `README.md` stating each corner's exceedance count,
  interval, sample-size verdict and control verdict beside the predecessor's.
- `test_build_por_thresholds_vup_yield.py` — pins the successor's three
  artifacts to each other the same way, and that every measurement carries
  a control verdict. It reads the committed report and does not run `klt`.
- `_por_thresholds_vup_draws.py` — the one draw traversal both builders walk
  a corner's draws through (#823), so a replay cannot drift between them:
  the record's exact `valid` flag separates samples from excluded failures,
  a valid draw must carry a numeric `vup`, and a draw's `corner_id` loses its
  `/mc<n>` index to name its origin. Each builder keeps its own accounting
  and its own rule for which draws name a `source_corners` entry, and each
  test file pins its builder's rule and runs its documented `python3 -I`
  `--check` command.

**Only a committed decision record's limit.** A yield report is produced
for a row only where a committed DR states a limit for that quantity. The DR
is named as provisional in the sample set's `provenance.limit_source` (echoed
into the report's `source.provenance`), and the manifest keeps the row
`"ratified": false`. No `target_yield` is written for an unratified row: with
none, `klt yield` reports each measurement rather than failing it, and
`klt signoff` still applies the report's own sample-size and
negative-control verdicts. The report is produced with the pinned build and
its yield extra (`pip install "klayout-tools[yield]==0.9.2"`), from inside
the report's directory, so it records `"samples": "samples.json"` and `klt
signoff` resolves the sample set relative to the report from any
repository-root invocation.

**Pins.** The item 5 and item 6 citations carry no `content_hash`. A `klt
yield` report has no `provenance.input.content_hash` for `check-citations.py`
to compare a pin against (the grader hashes the named sample set itself), so
a pin there fails that checker closed. The `klt sim` envelopes record the hash
of a gitignored build netlist. CI byte-compares the re-rendered report, and
the DR-003 item 8 check verifies the preserved copy of that run's netlist.
Raw outputs of a *new* campaign go to the artifact store as described above.

## Regenerate

From the repo root, with the pinned build ("The pinned `klt` build" above;
evidence paths in the manifest are repo-root-relative and the command
resolves them against the process cwd). Item 9's records file must be tracked
in the Git index (its contents are read from the working tree), so add it
before rendering:

```sh
git add manifests/attestations/item-9.records
klt signoff --manifest manifests/sky130-temp-por.json --format json \
  > manifests/signoff-report.json
```

The block is mid-progress, so the command exits `3` by design ("rendered,
some items unmet" — see `docs/cli/signoff.md`'s "Exit codes"). Exit `0`
(all items met) is the normal, eventual goal; exit `1`/`2` is a broken
manifest or usage error and is always a failure.

## Kind: `analog`

The block is a temperature-sensor + power-on-reset pair — PTAT/CTAT sensing,
a bandgap-style bias core, a POR comparator with hysteresis, and a
reset-driver output chain. All four leaf cells plus `temp_por_top` are
SPICE/xschem analog circuits; there is no RTL, no synthesis step, and no
digital partition anywhere in `design/`. The README's "digital out via SAR
pairing" sensor-output stretch goal does not exist in this repo today, so
the block declares `kind: "analog"` — it is held to the ladder's Analog
column only (`docs/design-evidence-tiers.md` → "Block kind"). If a SAR
pairing ever lands, the kind becomes `mixed-signal` and the manifest must
declare the partition boundary and per-partition evidence.

## What each row does and does not claim

Per the grader contract (`klayout-tools`'s
[`docs/cli/signoff.md`](https://github.com/2AMLogic/klayout-tools/blob/main/docs/cli/signoff.md)
→ "Items 1, 2, 9, and 10: `klt signoff` cannot check topical relevance"),
the tool grades four of these items on "some passing envelope was cited",
never on topical relevance. Citing honestly is this repo's responsibility —
each citation below is the envelope that genuinely backs the claim, and its
blind spots are stated here (coverage honesty: a verdict's blind spots are
part of the claim and travel with it):

- **Item 1 — Design sources: `met`** via the artifact-anchored attestation
  `item-1.json` (22/22 checks, #220), pinned by an aggregate content hash
  over a *set* (`provenance.input.paths`: the 17 sources it records plus the
  inventory itself) — the same set form as item 2, unlike items 9 and 10,
  which are pinned to their single inventory file
  (`provenance.input.path`). Consequence: any design-source edit moves item
  1's aggregate hash, so after re-attesting you must also re-pin item 1 in
  `manifests/sky130-temp-por.json`; a `MISPINNED` from `check-citations.py`
  here means "re-pin", not "look for drift on disk". (Since klayout-tools#2718 items 1, 2, 9 and 10 accept
  only an artifact-anchored envelope, so the old native LVS envelope no longer
  satisfies it.) The inventory (`inventories/item-1.json`) lists the 10 xschem
  sources (`design/*.sch`, `*.sym`), the export tool and `design/xschemrc`,
  and the 5 committed netlists. Each netlist carries the freshness check
  `python3 design/netlist.py --check`, which passed on all 5 (netlists
  reproduce byte-for-byte). **Route and version:** run locally with the
  worker's PATH xschem, XSCHEM V3.4.7 (>= 3.4.5 is required; 3.4.4 does not
  evaluate `expr()`), against the sky130 PDK; no `--xschem-binary` pin and no
  `--backend batch`. **Limits:** it shows the committed netlists are what the
  committed schematics export, not that the circuit is right. The five
  `python3 design/netlist.py --check` freshness commands need xschem and the
  PDK, so they are marked `"local_only": true` in the inventory and are
  **never run under `--check` on any host** — including a worker that has
  xschem (see "CI: freshness is enforced" below). A schematic edit that stops
  reproducing its netlist is therefore caught only by re-attesting, or by
  running `python3 design/netlist.py --check` directly. What `--check` *does*
  enforce, on a stock runner and since #303 unconditionally: all 17 files
  this envelope recorded a `content_hash` for are re-hashed, and the
  aggregate input pin, the check count and every committed outcome are
  diffed, so an edited source turns the `signoff` job red. That is the gap
  that let `design/netlist.py` sit stale in this envelope from `6d11c6ec`
  until #298 with every job green — at the time the manifest pinned the
  envelope to its *inventory* file's hash, never to the sources, so nothing
  in the graded chain noticed. (Today item 1's pin is the aggregate over the
  sources and the inventory, but the graded render still compares
  pin-to-recorded and never re-hashes disk, so the conclusion stands.)
  After editing anything in the inventory, re-run `klt signoff --attest 1
  --inventory manifests/inventories/item-1.json -o
  manifests/attestations/item-1.json` locally (that run *does* execute the
  five freshness checks), then re-cite and re-render.
- **Item 2 — Layout: `met`** via the hand-written artifact-anchored
  envelope `attestations/item-2.json` (#240; `klt signoff --attest` does not
  cover item 2, so `layout/bin/attest-layout.py` writes it). It binds, as a set
  (`provenance.input.paths`), the committed `layout/temp_por_top/temp_por_top.gds`
  and its recipe `layout/temp_por_top/cell.json`, and carries a regeneration
  claim: the script rebuilds the stream from the recipe and refuses to write
  the envelope unless the rebuild is byte-identical. Any edit to either file
  (or to a leaf stream the top embeds) turns the row `stale_evidence`.
  **What it does not claim:** presence and reproducibility only. The top's
  recorded checks are *not* cited — DRC is clean (0 violations), ERC clean
  (0 findings), and an LVS `match` (154/154 devices, 71/71 nets) with the
  native-Vt `XMASSIST` included and no exclusion (#453 re-rendered the top
  from the current leaf streams at klt `0.9.2`, and #643 re-rendered it
  again at the layout pin `ae519b7923a1`; #467 drew the 5 V `hvi` marker
  at that same pin and turned the flavour compare on, see item 4 below). See
  `layout/temp_por_top/README.md`.
- **Item 3 — DRC clean: `met`** via `layout/temp_por_top/drc.json` (`status:
  clean`, 0 violations), pinned to
  `content_hash sha256:ca234a2c…a372e72813`, the sha256 of the committed
  `layout/temp_por_top/temp_por_top.gds` the run executed on, so the
  citation is provably fresh against the current artifact (CI re-asserts
  this). T1 is block-scoped (#259), so this grades the block's own layout,
  not a sub-block. **Scope disclosure, per item 3's own claimant-enforced
  rule:** the graded coverage gaps are quoted verbatim in the committed
  report's `citation.coverage` block: 8 drawn layers with no rule (the
  pin-text purposes `67/5`…`72/5`, plus `82/44` and `83/20`; it was 9
  before #643, which moved the DRC to a build that checks `66/13`); the
  skipped rules are `angle`/`ongrid` checks for layers this
  stream does not draw plus the `capm2.*`/`met4.enclosing.capm2.1`
  second-MiM rules; and `deck_scope` lists the deck chapters the run was
  measured inside. The envelope's own `coverage` adds two disclosures at
  this build: `unmodeled_notes` states that the deck does not check
  nsdm/psdm implant enclosure of diffusion or tap, and `ct.1` joins
  `unmodeled_rules` (`difftap.10` leaves it, now checked). The deck also
  records `released: false`, because the pinned build is a post-tag commit.
  A `met` verdict here does not assert those gaps were
  acceptable — it asserts the run was clean inside the coverage it had, and
  this README is where the gaps are disclosed.
- **Item 4 — LVS clean: `met`** via `layout/temp_por_top/lvs.json`. The
  block-level `temp_por_top` LVS reports `status: match`, **154/154
  devices and 71/71 nets**, with the native-Vt `XMASSIST`
  (`sky130_fd_pr__nfet_05v0_nvt`) included on both sides — the #453
  re-render recomposed the top from the current leaf streams and retired the
  `lvs.drop_prefixes` exclusion that klayout-tools#2912 once forced, so this
  is a full-block compare. **The compare covers MOS flavour since
  #467**: every 5 V device is drawn with its `hvi` marker, `cell.json` sets
  `compare_mos_flavour`, and swapping one reference card's flavour in a
  scratch copy gives `mismatch` (153/154). A flavoured compare extracts the
  layout inline, so the envelope names `temp_por_top.gds` as its layout input,
  not the extracted netlist, and `check-citations.py` re-hashes that GDS. For
  the same reason `counts.pins` reads 71 on the layout side (it was 9): each
  labelled net counts as a pin, and `pin_set_difference` lists the extra
  names. They are not opens -- see `layout/temp_por_top/README.md`. It also
  carries disclosed warnings: the `PNP` compare is scoped to `NE`, so `AE`
  is not verified; the reference has `R=0`/`C=0` placeholders on the
  `res_xhigh_po` and MiM caps, so their values are not compared; and the
  reference is flattened. The match covers topology, MOS `L`/`W` and MOS
  flavour. The envelope
  carries no `power_connectivity` verdict, because that sub-check does not
  arise for an analog SPICE-reference compare. The `bias_core` sub-block
  LVS (51/51 devices, 27/27 nets) is sub-block evidence and is no longer
  cited.
- **Item 5 — Corner verification vs a ratified spec: `unmet`
  (`no_limits_checked`)** (#458). The target spec is only **partially
  ratified** (DR-003 is `ratified`, scoped, issue #78: operating temperature
  and supply are final; six rows, including POR thresholds, hysteresis, Iq
  and supply-ramp coverage, stay `[TBD]`; `spec/target-spec.md` holds only
  those two ratified rows, not a complete ratified table). The manifest now
  declares the eight target rows under `spec_rows."5"`, in README table
  order, and cites the committed `klt sim` envelope of each campaign that
  has one.
  - **Rows**: `operating-temperature` and `supply` carry no flag (ratified
    by DR-003). `temperature-error`, `sensor-output`, `por-thresholds`,
    `por-hysteresis`, `iq` and `supply-ramp` each carry `"ratified": false`.
    `sensor-output` is also a declared `gap`: no testbench drives the
    PTAT/CTAT pads at the DR-005 pad loads (the accuracy campaign records "no
    ADC/buffer/pad load"); the bench is #598 and the row's ratification is
    #137.
  - **Citations**: `sim/por-comparator-thresholds/corners/20261009-054331-79eebd4-real-bias-core/r100/klt-report.json`
    for `por-thresholds` (the real-bias-core primary sweep whose traces gave
    DR-004 §2a its corner envelope), the eight rate envelopes of the
    as-drawn ramp grid (all nine are on the old PDK pin; see
    "Item 5: old-pin envelopes" below),
    `sim/supply-ramp-top/corners/20261010-015905-fbd6329/r*/klt-report.json`,
    for `supply-ramp`, and
    `sim/dr003-rows-startup-check/netlist-snapshots/20261203-234637-e3587f4a/batch/klt-report.json`
    for `operating-temperature` and `supply` (#605), and
    `sim/dr003-rows-temp-core-startup{,-en-delayed}-check/netlist-snapshots/20261223-165349-a5fb4721/batch/klt-report.json`
    for the same two rows (#615; both `status: fail`, 16/20 and 19/20, cited
    as FAILs), and
    `sim/dr003-rows-por-chain-check/netlist-snapshots/20261223-174640-91caca65/batch/klt-report.json`
    for the same two rows through the POR signal path (#614; `status: pass`,
    20/20), and
    `sim/supply-ramp-top/netlist-snapshots/20261223-171102-137b59ea-endpoints/batch/klt-report.json`
    for the same two rows on the assembled `temp_por_top` (#616;
    `status: fail`, 15/20, cited as a FAIL). **Every comparator and
    ramp envelope fails, and that is the honest result.** Each is
    observation-only: `coverage.measurements_with_limits` is 0, and the
    measurements are end-point observations (`vdd_end` and `por_raw_max` in
    the comparator envelope; `resetn_end`, `resetn_max`, `por_raw_max`,
    `vdd_end` and `ibias_end` in the ramp envelopes). The grader refuses each
    as `no_limits_checked` and lists both rows in `detail.failed_rows`. The thresholds, the hysteresis
    and the ramp transition verdicts are extracted from the waveforms by the
    harness after the run (`threshold_extractor.py`, `ramp_checker.py`) and
    recorded under `sim/*/records/`; no envelope carries them as a
    measurement with a limit. That is a harness shape, not a design verdict:
    a campaign covers a row only once its `klt sim` request declares the
    row's quantity with `limits` and a `spec_row` tag, and a FAIL found that
    way becomes a design-iteration issue rather than an omitted citation.
  - **Not cited**: the comparator record's half-rate guard envelope (`r50`),
    because rate consistency is a between-envelope comparison the harness
    records, not a quantity either envelope measures; the `diag-mn1-l20`
    ramp envelopes, a diagnostic variant that is not the design; and the
    all-`error` as-drawn envelopes of `20261009-024606-285dd08`, which failed
    on a model bin before the #101 fix and which
    `20261010-015905-fbd6329` re-ran.
  - **`detail.uncovered_rows`** lists `temperature-error`, `por-hysteresis` and
    `iq`. The accuracy-MC campaign records its results in the harness records.
    The Iq campaign committed two E10 reports under
    `sim/iq-top/corners/20261009-191705-df85523/` (`iq-total.klt-report.json`
    and `por-iq.klt-report.json`) and the E12 solver-sensitivity reports under
    `sim/iq-top/corners/20261011-073715-9d8605a-solver-sensitivity/`. Each
    reports `coverage.measurements_with_limits: 0`. Newer Iq runs store their
    raw outputs in the artifact store. The `iq` row still awaits a ratified
    limit and a measurement graded against it.
  - **`detail.row_sources`** credits `operating-temperature` and `supply` as
    `"derived"`. The `dr003-rows-startup-check` request tags each measurement
    with its row and limits. The envelope passed all 45 corners and applied
    all 900 limit checks. These checks cover cold-start branch selection and
    settling of `bias_core` at the range endpoints. The two sensor envelopes
    tag their measurements the same way (16 per request, 640 limit checks
    applied each) and fail 4 and 1 corners respectively, all non-physical, so
    each is graded `unmet` / `check_failed`; with a passing citation per row
    the rows' own status does not change. The POR signal path's envelope
    (`dr003-rows-por-chain-check`, [DR-012](../spec/decision-records/DR-012-por-chain-cold-start-row-check.md))
    tags 21 checks per row the same way and passes all 20 endpoint corners with
    1680 limit checks applied; it covers `por_comparator` and `por_output_chain`
    under real shared-bias drive, not `temp_por_top`. The assembled-bench
    endpoint envelope
    (#616, [DR-013](../spec/decision-records/DR-013-assembled-bench-endpoint-check.md))
    tags the same two rows on the as-drawn `temp_por_top` at the 20 DR-003
    endpoints and 100 kV/s (12 measurements, 360 bounds applied) and fails 5
    corners, all non-physical, so it too is a cited FAIL
    ([E26](../docs/characterization-report.md#e26): 1 solver/nonphysical
    artifact, 4 unresolved), not a second credit.
    [DR-009](../spec/decision-records/DR-009-operating-range-row-check.md)
    defines this scope. Before #605, none of the 117 `*klt-report.json` files
    under `sim/` at `570e77c0` carried a limit. Seven were empty files from
    the fleet-refused `20261009-055755-5346c37` run.
- **Item 6 — Statistical claims carry Monte Carlo evidence: `unmet`
  (`undersized_sample`)** (#458). `spec_rows."6"` declares the three
  statistical rows, `temperature-error`, `por-thresholds` and
  `por-hysteresis`, all `"ratified": false`, and cites one `klt yield`
  report for `por-thresholds` (`yield/por-thresholds-vup-999676dc/`, #749;
  see "Yield evidence" above). It is derived from the committed mismatch-MC
  record `20261221-225231-999676dc-real-bias-core-mismatch-mc` (15 corners x
  1,000 valid `vup` draws, none excluded, current PDK pin), against the one
  limit a committed decision record states for that row: DR-004 §2b's
  provisional "VPOR-up, max < 2.97 V". 265 of the 15,000 draws exceed it. The
  report's sample size is sufficient at 14 corners and `insufficient` at one,
  `vup_ss_125C`, so the grader refuses it as `undersized_sample`; its
  known-bad negative control is `detected` at all 15 corners. It replaced the
  #458 report on record `20261123-210355-a21a8ca0-real-bias-core-mismatch-mc`
  (20 draws per corner, no negative control, 5 of 300 over the limit), which
  stays committed. No
  `target_yield` is declared, because none is ratified, and all three rows
  stay in `detail.unratified_rows`. `temperature-error` is left uncovered on
  purpose: DR-007's ±12 °C / ±4.5 °C are worst-corner 3σ figures for the
  proposed chopped, degenerated `temp_core`, so applying them to the baseline
  all-terms campaign (the unchanged design, 3σ = 77 °C) or to the PNP-only
  measurements would grade a different quantity of a different design; the
  like-for-like report waits on #462. `por-hysteresis` is uncovered because
  no committed DR proposes a mismatch window for it (DR-004 §3b), and none
  is invented.
- **Items 7, 8 — `unmet` (`no_evidence`)**, each for a real reason: no
  `klt pex` report exists (item 7 rejects every
  other evidence kind, and none is cited pretend-adjacent); the aggregated
  block-level characterization artifact for item 8 exists
  (`docs/characterization-report.md`, #31, refreshed in #122 and guarded by
  `.github/scripts/check_characterization_coverage.py` so every `sim/`
  experiment with records is cited), and since #459 it has a `klt signoff
  --attest 8` inventory (`inventories/item-8.json`, see "Item 8 inventory"
  above) — but that attestation fails (35/39 checks at `klt 0.9.2`, 50/54 at
  the pinned build; four rows cite no
  envelope), so there is no envelope to cite and item 8 stays `unmet`. The
  report itself states FAILs and gaps as such; it is not a passing check and
  is not cited pretend-adjacent.
- **Items 9, 10 — `met`** via artifact-anchored attestations (#186), each
  pinned to its inventory by content hash. The inventories live in
  `manifests/inventories/`; the passing envelopes `klt signoff --attest N
  --inventory ... -o` produced live in `manifests/attestations/`.
  - **Item 9** (`item-9.json` + `item-9.records`, record format since #399):
    50 files present (every `sim/*/experiment.json`, testbench schematic or
    `.spice`, campaign runner, the corner runner, `sim/pdk.json`,
    `spiceinit`, `xschemrc`), the cold start, and the PDK/tool pins —
    104/104 checks at the last re-attestation, of which the 54 judgments are
    committed in the envelope and the 50 file hashes one line each in the
    records file. The envelope also lists the covered set, so two PRs that
    edit different covered files merge without touching it — see "Item 9:
    per-file records that Git can merge" above for the format, the renewal
    commands and the measured merge. `sim/pdk.json` is inventoried, so a PDK
    re-pin (#188) changes its line and the next `--check` drifts until the
    records are renewed. **Limits:** the cold start is
    `python3 sim/bin/corner-run.py sim/bias-core-smoke --dry-run`. It netlists
    the testbench with xschem and prints the corner list and one deck. It does
    **not** run ngspice, so it shows the harness starts cold, not that any
    result is right (the PVT-corner results are in `sim/*/records/`, graded by
    no klt check). The `pins` block (PDK `f6eeac7…`, ngspice 46, xschem
    3.4.7, klt `0.10.14.dev1019+g5e4add8f2ab8`) is recorded as claimed (the
    current-pin records ran on fleet ngspice-47); klt checks the block is
    non-empty and, for the `klt` entry only, that it names the running build —
    not that the installed PDK, ngspice or xschem match. The cold start needs
    xschem and the PDK, so it is
    marked `"local_only": true` and is **never run under `--check` on any
    host**; re-attesting runs it, as does `python3 sim/bin/corner-run.py
    sim/bias-core-smoke --dry-run` on its own. CI does re-attest the rest of
    the evidence unconditionally (since #303): all 50 files are re-hashed and
    their lines compared, and the judgment envelope, the inventory pin and
    every committed outcome are diffed — which is how 8 of them were found
    stale on `main` while the envelope was still one file.
  - **Item 10** (`item-10.json`, 10/10 checks): `spec/target-spec.md` (the ratified rows), `LICENSE` and
    both workflows present, plus six stdlib-only audit commands
    `self-checks.yml` also runs (netlist pinout invariants, JSON
    well-formedness, characterization coverage, append-only checker
    selftest, ramp and brown-out checker selftests). **Limits:** it does not
    run the SPICE campaigns, layout composition, DRC/LVS or the
    `unittest` suites, and "CI passed" is not a check (a `gh run view`
    query would need credentials and a network). Hygiene here means the
    files exist and the cheap audits run clean.
- **Item 11 — Power delivery (structural): `met`**
  (#259, #260). It cites the block-level
  `layout/temp_por_top/erc.json` (pinned to the GDS
  `sha256:ca234a2c…a372e72813`, the same pin as item 3) and item 4's
  `layout/temp_por_top/lvs.json`. The ERC run uses the block-specific supply
  spec (`layout/temp_por_top/erc-supply-spec.json`, with the `NT` well tie
  for the `temp_core` nwells of `XMI1`/`XMI2`) and reports
  `erc_status: clean`; at the layout pin (klt `0.10.1.dev489+gae519b7923a1`
  since #643, `0.9.2` before it) it is run with `--deck sky130`, which
  the build needs to decide substrate isolation for `erc.supply_short`
  (without the deck the check reports `substrate_isolation_undecidable` and
  this row goes `unmet`). VDD and VSS are each one island at the top. The LVS
  half is item 4's full-block match (154/154, no exclusion). Until #259 this row
  cited `layout/bias_core/`, which overclaimed: T1 is block-scoped, and the
  `bias_core` evidence (`layout/bias_core/erc.json`,
  `pad-island-census.json`) is sub-block evidence only and is not cited.

A nearly-all-`unmet` manifest is a correct result — "the honest
machine-readable statement of the gap" — and that is what these rows are.
No envelope is cited that does not support the item it backs, and no row
goes green on evidence it does not actually have.

### Item 5: old-pin envelopes, reviewed (issue #683)

Reviewed on 2026-12-23 against the `sim/pdk.json` pin (open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`). **Result: no citation changed,
`signoff-report.json` was not re-rendered, and no verdict moved.**

- **On the pin, no action**: the DR-003 startup envelope
  (`20261203-234637-e3587f4a`, items 5 and 8) and the item 6 yield report
  (`por-thresholds-vup-999676dc`).
- **Documented exception (#780): nine cited envelopes are on the old pin**,
  open_pdks `c6d73a35f524070e85faff4a6a9eef49553ebc2b`. That pin comes from
  their records; the envelopes themselves carry no runner PDK stamp. Item 5 and
  the item 8 inventory cite all nine.

Each one has a current-pin successor envelope, but only in the artifact store:

| Cited envelope (old pin): experiment, record, rate | sha256 | Successor record (current pin) | Stored successor envelope, sha256 |
|---|---|---|---|
| `por-comparator-thresholds` `20261009-054331-79eebd4-real-bias-core` `r100` | `7900b38e90ca…` | `20261220-040528-63dfa644-real-bias-core` | `a7bc1630f3d4…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r1e06` | `54261c9e38be…` | `20261220-131121-604b257d` | `5e1d9fada4f7…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r500000` | `468420fa2a46…` | `20261220-131121-604b257d` | `59530cb23206…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r100000` | `c7083cf8cb45…` | `20261220-131121-604b257d` | `df5374aa445d…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r50000` | `fc734363fa13…` | `20261220-131121-604b257d` | `85c3d88e8c21…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r10000` | `d2fb70a8c649…` | `20261220-131121-604b257d` | `95a8e5bb268f…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r5000` | `293db5730e1e…` | `20261220-131121-604b257d` | `aef5aefff24f…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r1000` | `a980a3e61666…` | `20261220-131121-604b257d` | `624153065574…` |
| `supply-ramp-top` `20261010-015905-fbd6329` `r500` | `d4661888e2f2…` | `20261220-131121-604b257d` | `b4f03d694078…` |

The stored object for a row is
`sim/.work/.stage/<experiment>/<successor record>/<rate>/klt-report.json`, listed
with its full sha256 in `manifests/artifacts/<experiment>-<successor record>.manifest.json`.
Fetch it with `klt artifact get` on that manifest. Each successor ran its
predecessor's own decks, so these are the pre-#455 `bias_core` circuit too.

Why the successors are not cited: `klt signoff` needs a file in the tree.
`check_records_append_only.py` closes `sim/*/corners/` to new files, and
`check_artifact_manifests.py` rejects a tree copy of bytes that are already
stored. Reformatting the JSON to change its bytes, or relaxing either check,
would defeat the rule. Allowing a stored envelope in the tree was decided
against (#780, below).

Citing them would not turn the item green. They are observation-only like the
nine they replace, so the grader would still refuse them as `no_limits_checked`
(a trial `klt 0.9.2` render recorded in #683 changed only the citation paths).
The current-pin results themselves are in `docs/characterization-report.md`
(E8, E9 and section 7).

**Decision (#780, 2026-12-23): the nine old-pin citations stay, as a
documented exception.** Signoff keeps citing the old-pin envelopes for
`por-thresholds` and `supply-ramp`, and the item 8 inventory keeps its nine
entries, so item 8 and the graded rows still agree on which envelope backs a
row. No check is relaxed, no citation changes and `signoff-report.json` is not
re-rendered. The two alternatives were rejected:

- *Materialise a stored successor for signoff*, by fetching it before
  `klt signoff` or by committing a copy. `signoff-manifest.yml` runs on
  `ubuntu-latest`, which has no artifact broker (`klt artifact get` and
  `verify` need one and run from fleet workers), so a fetch step cannot be
  relied on there. A committed copy outside `sim/*/corners/` fails
  `check_artifact_manifests.py` (a tracked, same-experiment byte copy of a
  stored object); a copy under `sim/*/corners/` fails
  `check_records_append_only.py` (closed to added files); reformatting the
  JSON to change its bytes evades the first check and defeats the rule. Every
  route weakens an append-only or artifact guard, and none moves the grade:
  the successors are observation-only and would be refused as
  `no_limits_checked` exactly as the nine are.
- *Drop the nine citations from item 5.* The item stays `unmet`, but its
  reason changes from `no_limits_checked` to `partial_coverage`,
  `failed_rows` empties and `por-thresholds` and `supply-ramp` move into
  `uncovered_rows` (a `klt 0.9.2` trial render with only those nine removed;
  `t1_met_count` stays 7). The report would then say that nothing ran for
  those two rows, which is false: evidence exists and carries no limits. That
  hides the gap instead of stating it.

**When to revisit.** The exception stands until a current-pin envelope for one
of these rows declares the row's quantity with `limits` and a `spec_row` tag,
as the DR-003 startup envelope does for `operating-temperature` and `supply`.
Only then can a citation change a verdict, and the storage question must be
solved for that envelope before it replaces the old-pin citation for its row.
Until then the nine are cited for what they are: committed, append-only
evidence that the comparator and ramp campaigns ran, not a limit check. The
current-pin results are quoted from the records in
`docs/characterization-report.md` (E8, E9 and section 7), which needs no
signoff citation.

## CI: freshness is enforced, not remembered

`.github/workflows/signoff-manifest.yml` re-runs the graded report on every
push/PR:

1. installs the **same pinned `klt` build** the committed report was
   rendered with (a `pip install` of the immutable Git revision named under
   "The pinned `klt` build" above, asserted by its version string — the
   tier skeleton is bundled inside the installed package, so a checklist
   change like the 2026-09-17 item-11 addition only reaches this repo
   through a deliberate pin bump),
2. re-runs `klt signoff --manifest manifests/sky130-temp-por.json --format
   json`, accepting exit `3` (rendered with unmet items — the block is
   mid-progress) as success and failing on `1`/`2`,
3. byte-compares the fresh output against `manifests/signoff-report.json` —
   any drift (a cited envelope's status changed, a report was regenerated
   against a new artifact, a stale pinned hash, a bumped `klt` with a new
   checklist) fails the build, and
4. re-attests items 10, 9 and 1 against their committed envelopes
   (`klt signoff --attest N ... --check`), **unconditionally — no toolchain
   guard, no skipped step**. Each `--check` re-hashes every file that item's
   inventory lists (4 + 50 + 17 = 71 today) and diffs the whole envelope:
   the input pin (item 1: the aggregate over its sources and inventory;
   items 9 and 10: the inventory file's hash), the check count, and every
   committed check outcome. For item 9, in record format, `--check` reads
   the format off the committed envelope and compares `item-9.records` line
   by line beside the judgment envelope: a changed, missing or extra line is
   one `drift[]` entry naming the member (`records.<path>.sha256`). So
   an edit to any attested design source, testbench or hygiene file that
   lands without a re-attestation turns this job red.

   **What `--check` does not run, and on no host:** item 1's five `python3
   design/netlist.py --check` freshness commands and item 9's cold start are
   marked `"local_only": true` in their inventories. klt skips *every*
   `local_only` command whenever `--check` is given — this is not
   conditional on the toolchain being absent, so a local `--check` on a
   worker that *has* xschem does not run them either (#303). Each is
   reported as

   ```
   [SKIP] cold_start cold_start: python3 sim/bin/corner-run.py sim/bias-core-smoke --dry-run (local_only, not run; committed outcome: pass)
   ```

   carrying the attest-time outcome, never counted as passed by that run. A
   check that cannot run must never look like one that passed
   (`.loom/docs/ci-principles.md`), and this is what that looks like in the
   job log.

   **Re-verify the skipped commands locally** after changing `design/` or
   `sim/`, by either route:
   - re-attest, which does run them (and refuses to write a failing
     envelope): `klt signoff --attest 1 --inventory
     manifests/inventories/item-1.json -o manifests/attestations/item-1.json`
     (for item 9, the `--records` command under "Item 9: per-file records",
     which renews the records file beside the envelope); or
   - run them directly: `python3 design/netlist.py --check` and
     `python3 sim/bin/corner-run.py sim/bias-core-smoke --dry-run`.

   Both need xschem >= 3.4.5 and the sky130 PDK. And
5. re-hashes every committed file a *citation* envelope recorded a hash for,
   via `manifests/check-citations.py`:
   - the artifact behind each `content_hash` pin
     (`layout/temp_por_top/temp_por_top.gds`); and
   - the two compare netlists behind each unpinned LVS citation, against the
     envelope's recorded `environment.layout_sha256` /
     `reference_sha256`.

   This closes the same class of gap for the citation shapes that step 4's
   `--check` closes for the attestation shapes: `klt signoff --manifest`
   grades a citation against the hash the envelope *recorded*, never against
   the file on disk, so a redrawn GDS would otherwise leave the pin, the
   re-rendered report and the byte-compare all agreeing with an artifact
   that no longer exists.
   `manifests/test_check_citations.py` covers the checker in
   `self-checks.yml`.

   **Both shapes of indirection above those hashes are walked (#302).** An
   item's `evidence` entry is either one citation object or a **list** of
   them — item 11 cites `erc.json` and `lvs.json` together — and every
   citation in a list is checked. An envelope's `file`, in turn, is either a
   plain path string relative to the envelope's own directory (`drc.json`'s
   `"temp_por_top.gds"`) or the schema-2 object
   `{"path": ..., "scope": "repo"}`, whose `path` is relative to the repo
   root (`erc.json`). The two resolve against different roots, so the
   distinction is load-bearing rather than cosmetic.

   Until #302 the checker skipped any entry that was not a citation object,
   which silently dropped item 11 in full while the summary line still read
   clean. Nothing was actually unhashed — item 11's `erc.json` pins the same
   GDS as item 3 and its `lvs.json` is item 4's — so the coverage was
   incidental to two other items rather than stated, which is the shape a
   real gap arrives in. The run now reports **6** pairs where it reported 3.

   **An entry the checker cannot map is an `UNMAPPABLE` failure, not a
   skip** (`.loom/docs/ci-principles.md`): an evidence entry that is neither
   a citation object nor a non-empty list of them, a citation naming no
   string `file`, or a `file` object that is not `scope: "repo"` with a
   string path (`klt` reports a file outside the repo as
   `{"path": null, "scope": "external"}`, which carries nothing committed to
   re-hash). These shapes are few and repo-controlled, so failing costs
   nothing and silence costs the whole item. The label is deliberately not
   `STALE` — nothing drifted, so "re-render the evidence" is the wrong
   remedy; fix the manifest entry or the envelope instead.

   This says nothing about an envelope's *contents*: a readable envelope
   carrying no recognized hash shape still contributes zero pairs and stays
   green, which is how the attestation envelopes of items 1, 2, 9 and 10
   pass through here while step 4's `--check` owns them.

   **Decision (#303): `check-citations.py` does not re-hash
   `attestation.checks[]`.** #299 gave it a second branch that did, because
   items 1 and 9 could not be re-attested in CI at all. Marking their
   toolchain-bound commands `local_only` removed that premise: step 4 now
   re-hashes the same 61 files on the same runner, and more besides. Keeping
   both would be two mechanisms for one behaviour, and the repo-owned one
   hides the pinned tool's feature this canary exists to exercise, so the
   attestation branch was removed and the script narrowed back to the
   citation shapes. The one thing lost is klt's drift diff naming the
   drifted file by index (`attestation.checks.17.content_hash`) rather than
   by path, where the repo-owned checker printed a `STALE <path>` line; that
   is a diagnostics gap in the tool, filed as klayout-tools#5460 per the
   friction protocol, not worked around here.

**Two assertions bound the *grade*, not just the render (#389).** The
byte-compare proves the committed report is a faithful render of the manifest;
it says nothing about what that render grades. A mis-pinned citation makes
`klt signoff` degrade the item to `unmet` / `reason: "stale_evidence"` while
exiting `3` as it always does, so the committed report then faithfully
records the regression and every gate above stays green (PR #385 did exactly
this to item 9, `t1_met_count` 7 -> 6). Two checks close it:

- **Floor on `t1_met_count`** -- the step "The graded T1 verdict must not
  regress below the committed floor" in `signoff-manifest.yml` reads
  `t1_met_count` from the *fresh* render and fails below `T1_MET_FLOOR`, a
  step-level `env:` literal (currently `"7"`). **Raising the floor in the
  same PR is the normal way to record progress** when an item becomes `met`;
  lowering it is a deliberate, reviewable one-line edit. The same step prints
  every T1 item with a non-null `reason` (today the four `no_evidence`
  items) on every run, so `stale_evidence` is visible in a green log. A
  comparison against the base branch's report was rejected: it needs
  baseline resolution for `push` vs `pull_request` and leaves a legitimate
  re-scope no reviewable escape hatch.
- **Pin check** -- `check-citations.py` requires every citation that carries
  a `content_hash` to equal the cited envelope's
  `provenance.input.content_hash` (the convention above: cite the
  envelope's *recorded input hash*, not the envelope's own file hash). A
  mismatch is a `MISPINNED` failure -- a third label alongside `STALE` and
  `UNMAPPABLE`, because nothing drifted on disk and the entry's shape is
  fine; the remedy is to re-pin and re-render. A pin whose envelope records
  no `provenance.input.content_hash` also fails (fail closed). A citation
  with **no** pin (items 4 and 11's `lvs.json`) is not pin-checked: whether
  a citation needs a pin is `klt signoff`'s call. The summary line reports
  both counts (6 artifact hashes, 6 pins today).

The floor catches the general class without naming the cause; the pin check
names the cause without catching a different one. The tool gap behind both is
filed as klayout-tools#5903 (no exit-status or threshold distinction between
"unmet: no evidence" and "unmet: stale pin") per the friction protocol.

When the layout or design evidence moves, regenerate the report
(`Regenerate` above), update any affected citation or pin in the manifest,
and commit them together — the workflow revision pin and the report move in
the same PR by construction.

Workflow edits carry the same obligation: item 10's hygiene roster pins
`.github/workflows/*.yml` by content hash, so any PR that touches a workflow
file stales its committed envelope by construction. Re-attest in the same PR
(`klt signoff --attest 10 --inventory manifests/inventories/item-10.json -o
manifests/attestations/item-10.json`) or the `signoff` job's unconditional
`--check` fails with `status: drifted`.

Provenance hygiene per `docs/design-evidence-tiers.md` ("Provenance hygiene
in evidence records"): the committed report cites repo-relative paths only
and embeds content hashes, never host or author identifiers.

## What CI covers (and does not)

Two workflows run on every push to `main` and every PR:

- `signoff-manifest.yml` -- the signoff freshness gate described above,
  including the `t1_met_count` floor and the manifest-pin check.
- `self-checks.yml` -- fast, deterministic, stdlib-only checks (no SPICE, no
  layout composition, no klt, no xschem):
  - every tracked file whose basename is `test_*.py`, each in its own
    `python3 -I` process. The step finds them with `git ls-files` instead of
    listing them, so a new stdlib-only test file is in CI as soon as it is
    tracked: no workflow edit, so no item-10 re-attestation. Hidden
    directories and `*/records/*` are skipped, and
    `design/test_netlist_klt_version.py` is excluded because it needs `klt`,
    which only `signoff-manifest.yml` installs; a test that needs `klt`, the
    sky130 PDK or xschem must be added to that exclusion list or it fails
    there. The step runs every file even after a failure and fails if
    discovery finds nothing. The three `klayout.db`-dependent cases in
    `layout/bin/test_pad_island_census.py` skip in CI (they need klt's
    interpreter);
  - `python3 sim/supply-ramp-top/ramp_checker.py` (transition-checker selftest
    fixtures; exits non-zero on any MISMATCH);
  - `python3 -I sim/brownout-top/brownout_checker.py` (brown-out waveform
    checker's 16 synthetic verdict cases; exits non-zero on any expected
    verdict or required failure-code MISMATCH; run directly, not via the
    campaign runner's selftest, so it writes no append-only record);
  - `python3 design/check_committed_netlists.py` (pinout / cross-cell
    invariants from `design/netlist.py` applied to the committed
    `design/netlist/*.spice`);
  - `python3 .github/scripts/check_json.py` (every `sim/*/experiment.json` and
    `sim/*/records/*.json` parses);
  - `python3 -I .github/scripts/check_characterization_coverage.py --selftest`
    and the real run (every `sim/<experiment>/` directory with records is cited
    by `docs/characterization-report.md`; citation coverage only, the numbers
    stay human-curated and are not checked).

Not covered: `python3 design/netlist.py --check` (committed netlists match the
schematics) and item 9's cold start need xschem and the sky130 PDK, so they are
not runnable on a stock runner -- they are marked `local_only` in their
inventories and are skipped by every `klt signoff --attest ... --check`, on this
or any host. Run them locally after schematic or `sim/` edits (or re-attest,
which runs them). Also not covered: any SPICE
campaign, `layout/bin/compose-cell.py --check` / layout composition, DRC/LVS,
and JSON schema validation (only well-formedness is checked). CI does not run
`klt signoff --attest 8` either: its attestation fails (see "Item 8
inventory"), so there is no envelope to `--check`; run it locally with the
pinned build after touching the inventory, the report or any cited envelope.
