# sim/brownout-top — as-drawn brown-out campaign (issue #116)

Records what RESETn does when the supply of the **unchanged assembled**
`design/netlist/temp_por_top.spice` (bias_core + temp_core + por_comparator +
por_output_chain, real shared IBIAS node, real RESETn -> temp_core.EN feedback)
dips and recovers, across three independent dip axes (floor, hold, falling slew;
recovery slew as a fourth, one-at-a-time axis) and the PVT grid. Rising-ramp
evidence (`sim/supply-ramp-top/`) cannot establish falling behavior
(`spec/porting-plan.md` §3.4). This is **not a spec claim**: no numeric brown-out
envelope is ratified (DR-003 §8) and no gf180mcu number is used anywhere.
Glitch characterization (POR_RAW- and VDD-referenced) is the sibling child of #106.

PTAT/CTAT are left open (the design has no output buffer), RESETn is unloaded,
nothing is replaced by an ideal bias or sensor, and the retired diagnostic XMN1
edit is not used (committed XMN1 is L=20 W=0.42).

## Files

| File | Role |
|---|---|
| `experiment.json` | the manifest: PVT axes, stimulus construction, the numeric exploratory grid and rationale, expansion policy, grading definitions, declared solver variants, the #153 tightened re-run set and the #779 `pass_to_fail_disposition` |
| `testbench/tb_temp_por_brownout.sch` | assembled-DUT testbench; BVDD builds power-up + one dip from `.param`s |
| `brownout_checker.py` | pure-stdlib waveform grader (+ synthetic cases) |
| `run_brownout_campaign.py` | `plan` / `run` / `collect` / `restore` / `adopt` / `probe` / `record` / `selftest` / `cost`; `--variant` selects a declared solver variant; `run --pilot`, `--only-job` and `cost` work on the declared fleet jobs of `tightened_rerun.job_split`; `run --submit-only` launches and `collect` attaches (`collect --grade` grades each job as it returns and drops its waveforms, `--only-job` collects named jobs); a job the fleet reports Spot-reclaimed is recorded from its status and submitted again by the next retry; a launch the fleet refused is not in flight, so the retry submits it again; every launch is appended to the run's launch ledger, from which `restore` / `adopt` rebuild a run directory on another host; `--decks-from` submits a predecessor record's committed decks and `record --supersedes` maps that record point by point |
| `selftest/test_brownout.py` | unit tests (axes independence, counts, accounting, append-only) |
| `selftest/*.wave.json.gz` | committed synthetic fixtures re-graded by the tests/self-test |
| `records/`, `corners/`, `netlist-snapshots/`, `launch-ledger/` | append-only evidence (the launch ledger: one JSON event per fleet launch, adoption, refusal and attach) |

## Stimulus

```
V(VDD) = min(vf, rup*t) - ex*( clip01((t-t0)*sf/ex) - clip01((t-t0-ex/sf-th)*sr/ex) )
ex = max(vf - vlow, 0)
```

* `vf` = **starting supply** (klt `supply_v`, 2.97/3.30/3.63 V); power-up is a
  100 kV/s ramp from a physical 0 V; `t0` = 10 ms (>2.3x the slowest RESETn release, 4.3 ms, in the #98 as-drawn record).
* `vlow` dip floor (absolute V), `sf` falling slew, `th` hold at the floor,
  `sr` recovery slew — four separate parameters. Fall time is `ex/sf` and
  recovery time is `ex/sr`: durations are **derived** from voltage excursion /
  slew, never a fixed duration, so the swept supply cannot couple into a slew.
* No-dip control: `vlow = 99` (ex = 0). Same windows, no dip.
* Observation: 10 ms after the recovery edge ends. `tmax` = min(10 µs, hold/6,
  shortest edge/12); the checker independently enforces a sample-gap limit
  (min(20 µs, hold/5, shortest edge/10)).

Grid (exploratory, bounded; see `experiment.json` `grid`): floors {2.0, 1.2, 0.4}
V × holds {10 µs, 100 µs, 1 ms} × fall slews {2, 50} kV/s at recovery
10 kV/s (18 requests), + recovery 1 and 100 kV/s at the center point (2), + the
control (1) = **21 requests × 45 PVT points = 945 declared points**. Cost is
binding: a first 3-slew/40 ms grid timed out on the fleet (see
`stimulus.cost_note`). The
expansion policy (add midpoints where a PASS/FAIL boundary appears, 10 kV/s and
100 kV/s slews, then 1 MV/s with finer `tmax`, …) is in the manifest; expansion is always a new record.

## Verdicts

`ERROR` (missing waveform/channel, bad data, convergence/model/backend error) >
`NONPHYSICAL` > `UNRESOLVED` (unviable baseline, truncated, sparse, stimulus
mismatch) > `FAIL` (resolved physical failure, trace kept) > `PASS`.
Points never simulated (unsubmitted, refused, no report) are `NOT_COVERED` and
are never counted as covered. A completed simulation is not a PASS. Codes and
definitions: `brownout_checker.py` docstring and `experiment.json` `grading`.

**Delivered bias** is measured explicitly: `+id` of bias_core `XMPIB`
(PMOS whose drain is the IBIAS node; BSIM4 `[id]` is positive for normal conduction,
KCL-checked against the consumer diode devices). The IBIAS **node voltage** is recorded
separately and never used as a current.

## Cold start

```bash
# toolchain (see sim/README.md): pinned PDK via ciel, ngspice, xschem, klt
python3 sim/bin/corner-run.py --print-env

# 0. checks that need no simulator
python3 sim/brownout-top/selftest/test_brownout.py
python3 sim/brownout-top/brownout_checker.py
python3 sim/brownout-top/run_brownout_campaign.py plan

# 1. (optional) ONE local single-corner probe: netlist / channel-name validation only
python3 sim/brownout-top/run_brownout_campaign.py probe --tag cube_v1.2_h0.0001_f2000_r10000 --tstop 3e-3

# 2. commit + push the source first (run refuses a dirty or unpushed tree), then submit the grid
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py run --run-id <id>
#    capacity refusals: re-run only the missing requests (earlier attempts are archived)
python3 sim/brownout-top/run_brownout_campaign.py run --run-id <id> --retry-failed --wait-for-capacity 600

# 3. grade + write the append-only record (refuses to overwrite)
python3 sim/brownout-top/run_brownout_campaign.py record --run-id <id>
python3 sim/brownout-top/run_brownout_campaign.py selftest
```

## Tightened-solver companion re-run (issue #153)

The default-deck record `20261010-222529-41bde9f` has 673 NONPHYSICAL points
whose brown-out behavior is unknown. #153 re-runs them with a **declared solver
variant**, not a circuit change. The variant and the re-run set were committed in
`experiment.json` before any tightened request was submitted:

* `solver_variants.reltol2e-4` appends `reltol=2e-4` to the testbench's one
  `.options method=gear trtol=50` line. Everything else is byte-identical to the
  default deck: circuit, stimulus `.param`s, `.save` channels, tstop/tmax, the
  corner matrix and `timeout_s`. The deck banner names the variant. The unit
  tests check that the options line is the only non-comment change.
* **Active variant `reltol2e-4-klu`** (declared 2026-10-12, in
  `tightened_rerun.variant_decision`, before any submission under it): the
  `reltol2e-4` SPARSE pilots both hit the runner-enforced **3600 s** whole-job
  limit — the runner executes jobs under `timeout 3600s` and ignores the
  request's declared `options.timeout_s=7200` — so no tightened point was
  graded and the measured SPARSE cost is x8 (whole-job lower bound) to x20
  (slowest corner). Of the pre-declared options (one corner per job; a longer
  job limit; a looser tolerance; KLU), the chosen one is **`klu` carried on the
  declared `.options` line**: the fleet runner ignores `options.ngspice_init`,
  so the netlist is the only way to select the KLU solver there — the same
  solver `sim/spiceinit` selects for every local run. ngspice announces
  `Using KLU as Direct Linear Solver` on stdout; the record reports how many
  graded point logs carry it (`netlist_klu_announced`), so a silent SPARSE
  fallback on the runner cannot hide. The variant is declared and reported as
  tolerance + solver together. The SPARSE pilot stays in
  `records/20261011-214916-183a3fc.md`.
* `tightened_rerun.rerun_tags` lists all 21 requests. Every request holds at least
  one source-NONPHYSICAL point, so whole 45-corner requests cover all 673 targets.
  The 272 source-physical points come along as controls, with request and PVT
  identities unchanged. A tightened run refuses `--only` tags outside this list.
* Physicality bounds and grading are **unchanged**. The bounded junction-clamp-scale
  undershoot stays NONPHYSICAL; a separate class would be its own declared
  decision.
* Changed control verdicts are evidence. Both outcomes are kept, and control
  agreement is not a precondition for publishing.
* **Fleet-job split** (operator ruling 2026-12-06, option a: fewer points per
  job, same tolerance; `tightened_rerun.job_split`). The two 45-point KLU
  pilots timed out like the SPARSE ones (`records/20261012-015426-2af9353-klu-pilot-timeout.md`),
  so a 45-point request is no longer submitted as one job. Each request's 45
  corners are grouped by (process, temperature): 15 groups of 3 starting
  supplies. Each declared pilot group is its own single-group job; the other
  groups of a process corner are packed into jobs of at most `groups_per_job`
  groups (`groups_per_job` is 3, 9 points per job, since the 2026-12-07 pilot
  measurement; it was 1 for the pilot stage). A job is one process corner x
  its temperatures x every supply, so it
  is exactly a klt corner matrix. Job id: `<tag>__<process>_<first temp>c[-<last temp>c]`.
  The deck, `timeout_s`, stimulus and checker are the request's, unchanged.
  Every point keeps its request tag and PVT identity and gains the job that ran
  it and that job's fleet id.
* **Waveform artifact cap** (`tightened_rerun.waveform_cap`, declared
  2026-12-07 before the remainder was submitted). One pilot point
  (`cube_v1.2_h0.0001_f50000_r10000` tt/27 C/3.63 V, job `klt-sim-842feeea6ef0`)
  converged in 273 s but wrote a 1.44 GB `waveform.raw` over klt's default
  1 GiB `options.waveform_max_bytes`, so klt skipped the waveform conversion
  and the point is ERROR (ungraded). Every job submitted after the declaration
  carries `options.waveform_max_bytes = 4294967296` (4 GiB). It is a klt
  artifact-conversion option: the simulated deck, solver, stimulus, windows,
  checker and physicality bounds are unchanged, and `waveform_vectors`,
  `save_vectors` and `waveform_decimate` are not used (they change what the
  physicality and resolution rules read). The three pilot jobs ran under the
  default cap and are kept as they ran; each job's request snapshot and the
  record's per-job `wave cap` column say which cap it ran under. A rawfile
  over the declared cap stays ERROR with the `waveform_too_large` diagnostic
  on record; the cap is not raised again inside a run.

```bash
# 1. pilot: ONLY the declared single-group timing jobs (job_split.pilot_groups), from a clean pushed commit.
#    --submit-only launches them and returns at once, so the jobs outlive the session that launched them
#    (a Builder step is often shorter than a fleet job)
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py run --variant reltol2e-4-klu --run-id <id> --pilot --submit-only --wait-for-capacity 600

# 1b. later, on the same host and worktree (the run directory is local, under sim/build/): attach to every
#     launched job, wait for it and write its report; nothing is launched.  --grade grades each job as its
#     attach returns and drops its waveform files (see "Grade cache")
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py collect --run-id <id> --grade

# 2. measure the pilot corners and project EVERY declared job against the 3600 s limit (no submission)
python3 sim/brownout-top/run_brownout_campaign.py cost --run-id <id>

# 3. re-declare tightened_rerun.job_split.groups_per_job in experiment.json to the largest value whose
#    every projected job fits the limit, and commit + push that before the remainder is submitted

# 4. remainder into the SAME run (refuses before a projection exists; defers jobs projected over the limit)
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py run --variant reltol2e-4-klu --run-id <id> --retry-failed --wait-for-capacity 600 [--only <tag> ...]
#    capacity refusals / lost jobs: repeat the same command (earlier attempts are archived)

# 5. grade + companion record; --compare-source defaults to tightened_rerun.source_record
python3 sim/brownout-top/run_brownout_campaign.py record --variant reltol2e-4-klu --run-id <id>
```

`--pilot` submits only the declared pilot jobs. The pilot jobs are the slowest
default-deck (process, temperature) group of `control` and of
`cube_v1.2_h0.0001_f50000_r10000`, plus that of the slowest request of the grid,
`recovery_v1.2_h0.0001_f2000_r100000`, so each returns in about one tightened
corner runtime. `cost` takes each measured pilot corner over the same point's
default-deck runtime, applies the largest ratio to every corner, and
list-schedules each job on the smallest whole-job parallelism the source record
shows, plus the observed job overhead. A pilot that hit the limit yields only a
lower bound and the projection says so. A job whose slowest corner alone is
projected past the limit cannot be made to fit by any split; `cost` reports
those jobs and their points.

`--retry-failed` submits every selected job that does not yet have a usable
report, including jobs never submitted. Before any non-pilot job goes out, the
run must hold a `cost-projection-*.json` with an estimate for every selected non-pilot job (`--allow-unprojected` overrides; a polling timeout is no pilot measurement, so a `cost` over only one measures nothing), and
a job the latest projection puts over the limit is deferred rather than run
into a certain timeout (`--allow-over-limit` submits it). A deferred, refused or
timed-out job stays NOT_COVERED or ERROR with its attempt and outcome in the
record. `--only-job <job id>` selects single declared jobs.

`run --submit-only` launches each selected job with `klt sim --submit-only` and
keeps the receipt as `job.json` in the job directory (`run.json` records
`submit_mode`). A receipt is not a report, so nothing is gradeable until
`collect --run-id <id>` has attached to the job (`klt sim --attach <job id>`,
which waits for it) and written `report.json`. `collect` never launches: a
receipt without a job id (a refused launch) and an already collected job are
skipped and said so; `--reattach` attaches again and archives the earlier
report. `--only-job <job id>` (repeatable) attaches to the named declared jobs
only, so a long run is collected in chunks and each `collect --grade` stores its
chunk's grades before the next chunk begins. `--retry-failed` refuses a run with
launched-but-uncollected jobs, and keeps (says `[kept]`, never launches) a job
the ledger records as collected whose report is not usable here — a failed
attach, or a report left on another host; `collect` attaches to it again. The
run directory is local to the host and worktree that submitted; from elsewhere,
attach by hand with the same request:
`klt sim <job dir>/request.json --backend batch --attach <job id> -o <job dir>/out --format json > <job dir>/report.json`,
or rebuild the run directory (each job's `netlist.spice` and `request.json`
from the same manifest, a `job.json` naming the fleet job id, and a `run.json`
whose `source` is the commit the jobs were launched from) and let `collect`
attach; `klt sim --job-status <job id>` says whether the fleet still holds the
job. Nothing is re-launched either way.

`report.json` is klt's JSON document alone wherever an attach writes it: the job
directory, or the `attemptN/` beside the job's own receipt when a later submit
has taken the directory. The launch ledger, the grader and the grade store then
read one report. A notice klt prints on stdout ahead of the document is logged
and kept beside the report as `klt.stdout-notice`, never inside it (the grader
parses the report strictly and would skip the job). A job recorded `collected`
whose report still holds such a notice, written before this rule, was never
graded: the next `collect --grade` attaches to the same fleet job again,
archives that report as `attemptN/`, and grades and stores the republished one.

An attach writes the notice and `klt.stderr` first and `report.json` last, so a
write that fails (a full disk) leaves no report and nothing reads as collected.
`collect` then exits 1 and names the job; the next `collect` attaches to the
same fleet job and records, grades and stores it once.

A terminal report of the current fleet job that the launch ledger never
recorded as `collected` (the append failed after the attach published it, or
the process died first) is recorded from the bytes on disk. The next `collect`
writes the missing `collected` event from that report (`recorded_from_disk`
true, `klt_exit` null) and asks nothing of the fleet: no attach, no job status.
The report and its waveforms stay where they are, so an unreachable fleet
cannot turn a result that is already here into a NOT_COVERED point. With
`--grade` the job is then graded and stored like any collected job. If the
append fails again, `collect` exits 1, names the job and leaves the report for
the next run. Two cases still attach: `--reattach`, as asked, and a report that
is klt's own interruption entries (no runner answered). An earlier attach that
timed out polling, or failed with an empty answer, is no record of that report:
only a `collected` event that carries a state or a report status counts.

`collect --grade` has finished a job once the ledger holds three events for the
report on disk: `collected`, `graded` and the `grade_stored` event citing the
store. A collect that stopped between two of them (a ledger append or the put
failed) exits non-zero, and the next `collect --grade` does not skip the job as
already collected. It takes up the step that is missing and attaches nothing:

- no `graded` event, the grade cache fresh for the report: the event is written
  from the cache, so nothing is graded twice. A waveform prune the earlier
  grade left unfinished is completed first (see "Grade cache"), so no grade
  goes on record while a waveform of its report is still on disk;
- a `graded` event with no `grade_stored` event: the grade is stored. When the
  earlier put did finish and only its citation is missing, the manifest that
  put wrote is cited instead, after every entry has been re-hashed against the
  files on disk, so nothing is uploaded twice;
- a job collected without `--grade`, its waveforms still on disk: graded in
  place and stored.

Only a job that nothing on disk can grade (no fresh cache and its waveforms
gone) is attached again. `--grade --reattach` runs the same grade step after
its attach.

A stored grade is restored the same way round: its `.log`, trace and
`graded.json` go into the grade cache first and the report into the job
directory last. A job directory that holds the stored report while the cache
lacks an entry the ledger cites for it, or holds one with another digest, is an
unfinished restore: `restore`, `collect` and `record` fetch that job again until
every cited entry is present and verified, so a record never publishes a grade
without the log and trace behind it.

**Spot-reclaimed jobs.** The fleet runs on Spot instances. A reclaimed job's
`status.json` says `interrupted`; klt's attach only polls it for
`batch.interrupted_grace_s` (1800 s unless the request says otherwise) while the
fleet's reconcile may relaunch it, and then reports every corner
`batch_job_interrupted`. `collect` therefore asks the fleet for each job's state
first (`klt sim --job-status`): a job that has been `interrupted` for longer
than that grace is recorded in the launch ledger as collected from that status
(the event's `basis` says so; no report exists), its receipt is archived as
`attemptN/` with the status beside it, and nothing is attached — `run
--retry-failed` submits the declared job again under a new fleet job id, and
the record's earlier-attempts line names the reclamation. A job reclaimed inside
the grace is attached as before, and `--reattach` attaches regardless. A job
whose only report says `batch_job_interrupted` is submitted again by
`--retry-failed` too, that report archived as the attempt's evidence; a
whole-job timeout is not retried. Should the fleet's reconcile relaunch the old
job after all, the resubmitted job is paid for twice — the exposure klt's own
`--resume` accepts, bounded by the same grace. In a record, a reclaimed job
whose launch the fleet accepted is not a fleet submit failure: its corners are
`NOT_COVERED` and the reclamation is in its earlier-attempts line. It is listed
as a submit failure only when the fleet refused an attempt made *after* that
launch, by the order of the attempts in the ledger (the standing's
`n_refused_since_launch`); a refusal the accepted retry got past stays in the
ledger and in the lifetime count `n_refused`.

**Launch ledger** (`launch-ledger/<run-id>.jsonl`, in the repository). Every
fleet launch is appended to the run's ledger as it happens: one JSON event per
line with the declared job, the fleet job id, the deck and request sha256, the
commit launched from and the klt receipt (`launched`, with the receipt;
`refused`, with klt's error envelope). `collect` appends `collected` (fleet
state, elapsed time, whether the report's deck and corners are this job's).
The ledger is committed with the step, so a Builder step that ends before its
fleet jobs return (twice on #153) no longer strands the receipts in a
git-ignored run directory on its own host.

```bash
# on another host (fresh worktree): the run directory is rebuilt from the ledger before anything else
python3 sim/brownout-top/run_brownout_campaign.py restore --run-id <id> [--variant <key>]   # explicit; `collect` and `run --retry-failed` do it themselves
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py collect --run-id <id> [--variant <key>]

# fleet jobs whose launching host is gone: register them from the jobs' own uploaded inputs
# (read-only: inputs/request.json + inputs/netlist.cir of each job's S3 prefix, an optional index.json)
python3 sim/brownout-top/run_brownout_campaign.py adopt --run-id <id> --variant reltol2e-4-klu \
    --job-inputs <dir> --source-sha <commit the jobs were launched from> [--abandon <fleet job id> ...]

# a link between a lost submit and a fleet job that rests on inference: withdraw it (one appended event; no recorded event is edited)
python3 sim/brownout-top/run_brownout_campaign.py unbind --run-id <id> --lost-attempt <ledger seq of the refusal> --fleet-job <fleet job id> \
    --reason "<why the evidence names no submission>" [--observed "<the fleet job's state as read now>"]
# a record written before the withdrawal: re-read its launch-ledger citation from the ledger as it stands (points and summary untouched)
python3 sim/brownout-top/run_brownout_campaign.py amend-ledger --record-id <record id> --reason "<why>"
```

`restore` regenerates each missing job's deck and request from the manifest and
refuses unless they hash to the digests recorded at launch; the receipt is
written back as `job.json`; `run.json` is created from the ledger's earliest
launch (its source commit, the variant, the declared split) and says it was
rebuilt. The `--retry-failed` guard against a double launch reads the ledger as
well as the local receipts. `adopt` matches each fleet job to the **one**
declared job whose deck hashes to its uploaded `netlist.cir` and whose corner
matrix is its uploaded request's (the runner-side form klt uploads: deck renamed
to `netlist.cir`, `local-parallel`, no `batch` block), requires every other
request key to equal the regenerated one, takes the waveform cap from the job's
own request (the pilot jobs ran under klt's default), rebuilds the job directory
with a receipt naming the fleet job id, and appends `adopted`. `--abandon`
records a fleet job that will never be collected (staged but never launched) and
writes nothing for it, so the job is submitted afresh by the next
`run --retry-failed`. Each resolution belongs to the attempt it names: abandoning
a job the ledger had already seen (the original a retry replaced) does not settle
a later lost submit, and `adopt` accepts a job beside attempts the ledger has
closed (collected or abandoned). The uploaded request is validated before either
disposition (a job whose request differs by one option is refused, adopted or
abandoned), and a fleet job another run's ledger already records as launched or
adopted is refused. An upload time inside a lost attempt's window cannot tell that
attempt's job from a concurrent run's identical one, so a disposition settles a lost
submit only when it names the attempt (`--lost-attempt <ledger seq of the refusal>`)
and gives the record tying the job to it (`--attempt-evidence`); otherwise the
attempt stays pending. A submit whose ledger write failed leaves
`ledger-unrecorded.json` beside its receipt: the job stays pending, `restore` does
not replace the receipt, and the next `restore` / `run --retry-failed` records the
submit as the ledger event it was. A report or stored grade counts only for the
fleet job of the current launch. Neither command launches anything. The record cites the
ledger (path, sha256, event counts, each job's launch standing, refusals,
abandoned fleet jobs). The run's committed pilot cost projections come back
too: a record of the run (`run_meta.run_id`) copied them into its netlist
snapshot, and `restore` copies each one the run directory lacks back in, so
`--retry-failed` finds the projection its cost rule requires and `record`
summarizes it.

**A link that rests on inference is withdrawn, not left standing** (`unbind`). Matching
inputs, an upload inside the attempt's window and the run's lease do not name a
submission: an independent submit of the same frozen request would show all three.
`unbind` appends one `attempt_unbound` event that names the attempt, the fleet job and
the events whose link it withdraws; no recorded event is edited, and the fleet job's own
disposition (abandoned, adopted) stays. From then on the link settles nothing. The
attempt is an unresolved lost submit again: whether it left a job on the fleet, and
whether that job ran, is not known. Its declared job is held against a further launch
(`run --retry-failed` refuses the run), and a record lists the attempt under its launch
ledger (`launch_ledger.unresolved_attempts`: the attempt, each withdrawn link with what
was observed of that fleet job, and every launch recorded after it). A launch recorded
after such an attempt keeps its own report and stored grade, because the report names
its fleet job: the points stay graded, and `restore` still fetches that grade on a fresh
host. A lost submit recorded after the current launch holds the directory, as before. A
link given afterwards with the record that ties the job to the attempt
(`adopt --lost-attempt --attempt-evidence`) settles it again.

A record written before the withdrawal is brought up to date with `amend-ledger`. It
replaces the record's `launch_ledger` block and each declared job's launch standing by
the ledger's present summary, keeps the earlier citation and every changed standing
under `amendments` (when, at which commit, why), and patches the Markdown twin with the
rendering's own difference so every other line keeps its bytes. It refuses unless the
tree is clean, the ledger the record cites is a byte-for-byte prefix of the present one,
only link or withdrawal events (`attempt_bound`, `attempt_unbound`) were appended, and
no job's launch, fleet job or collection differs. Anything that changes a launch, a
report or a grade needs a new record. Neither command launches or stores anything.

**Grade cache** (`collect --grade`). A 9-point tightened job brings home 6-14 GiB of
waveform (`waveform.raw` and `waveform.raw.json` per corner) and the whole run is
about 1 TiB, more than a worker holds at once, while the record needs each waveform
once. With `--grade`, `collect` runs the record's own walk as each attach returns
(the same `brownout_checker.py`, callbacks and `.log`/trace writers; there is one
grading path) and keeps what the record keeps of the job under
`sim/build/brownout-top/<run-id>/graded/<job>/`: its rows (`graded.json`, bound to
the report's sha256), each graded point's `.log` and change-triggered trace. Only
then are the waveform files removed from the job directory. `graded.json` lists
every file the prune is about to remove, with its size, under
`waveforms_to_prune` before the first one goes; when the prune is done the list
moves to `waveforms_pruned` and the `graded` event counts it. A prune that
stops part-way (an I/O error at one file, a failed final write) makes `collect`
exit 1 with no `graded` event, and the next `collect --grade` removes what is
left and records every planned file with the size it had. `record` reads a job
from the cache while the cache is fresh for the job's report and stages those files
as evidence; a job without a cache is graded from its waveforms as before. A report
whose waveforms are gone and whose cache is stale (a later `--reattach` replaced the
report) or absent refuses rather than grading every corner ERROR `no waveform
artifact`: attach and grade again. Every `graded` job is an event in the launch
ledger (fleet job, report sha256, outcome counts, files and bytes dropped) and the
record cites them; the deck and ngspice log each point's `.log` quotes stay in the
job directory, and each job's outputs remain under its S3 prefix for the fleet's
artifact lifecycle.

The record carries `comparison` in its JSON twin, with one row per declared point.
Each row holds the request tag, PVT id, role (`target` = source NONPHYSICAL,
`control` = source PASS/FAIL) and selected/excluded status. It also holds the
default and tightened verdicts, both physicality flags, both job ids, per-corner
runtimes and fail codes. Per-request rows give job ids, elapsed time, fleet outcome,
earlier attempts and NOT_COVERED/ERROR counts; with the split, each request also
lists every declared job with its own fleet job id, state, elapsed time, outcome,
earlier attempts and counts, and each point names the job that ran it. The markdown twin renders the
transition matrix, the changed controls, the per-request and per-job job tables and the
per-point table. The comparison refuses a broken join in either direction. A
refused or unsubmitted job stays NOT_COVERED, and an uncovered control is
counted separately rather than as a changed verdict. The pilot cost projections
(`cost-projection-*.json`) are copied into the netlist snapshot and summarized in
the record. The default-deck record is never edited. The new record names it as
**Companion of** and does not supersede it.

## Re-qualifying under a new PDK pin (issue #680)

`sim/pdk.json` was re-pinned for #188. A record cited as evidence under the
old pin is re-qualified by re-running **the same decks** under the new one, so
the runner-side PDK is the variable under test (the decks are held constant; the runner's ngspice and klt versions are not, and each record states its own). That is not what netlisting this
tree does: the live design has moved on since the predecessor ran (the #455
`bias_core` OK-detector fix changed `design/netlist/`), so a deck regenerated
here would put a different circuit under the comparison.

**Frozen decks.** `run --decks-from <record-id>` submits that record's
committed decks (`netlist-snapshots/<record-id>/<tag>.netlist.spice`)
byte-for-byte and nothing is netlisted: no xschem, no live DUT. Each deck is
verified before it is submitted, and a failed check refuses the submit:

* its sha256 equals **both** digests the predecessor record carries for the
  request -- the deck submitted and the deck its runner reported -- so it is
  the deck that ran, not a later edit of it;
* its single `.param` line is the stimulus the manifest declares for that
  request today, so the declared point is the point the deck drives;
* its single `.options` line is the declared default, so a frozen deck is a
  default deck: `--variant` is refused beside `--decks-from`.

`run.json`, every launch-ledger event and the record's `deck_source` block
name the deck source, and a run never mixes sources. `restore` rebuilds a
lost job directory from the snapshot (still hash-checked against the ledger)
without netlisting, and the frozen `run` submit (including `run --retry-failed`)
resolves no PDK either, so a frozen-deck run is resumable on a host that has no
PDK. The record's **Decks (frozen)** bullet states how many of the run's jobs
proved byte-identical to the predecessor's, and names the deck inputs of this
tree that differ from the predecessor's simulation commit.

```bash
# 1. from a clean pushed commit: the declared pilot jobs first (the cost rule is unchanged)
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py run --decks-from 20261010-222529-41bde9f --run-id <id> --pilot --submit-only --wait-for-capacity 600
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py collect --run-id <id> --grade
python3 sim/brownout-top/run_brownout_campaign.py cost --run-id <id>

# 2. the remainder into the same run (the same --decks-from; capacity refusals are retried by the same command)
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py run --decks-from 20261010-222529-41bde9f --run-id <id> --retry-failed --submit-only --wait-for-capacity 600
KLT_SIM_BACKEND=batch python3 sim/brownout-top/run_brownout_campaign.py collect --run-id <id> --grade [--only-job <job> ...]

# 3. the successor record: --supersedes maps the predecessor against it point by point
python3 sim/brownout-top/run_brownout_campaign.py record --run-id <id> --supersedes 20261010-222529-41bde9f

# the checker self-test is re-run and mapped case by case the same way
python3 sim/brownout-top/run_brownout_campaign.py selftest --supersedes 20261010-222928-0265c45-checker-selftest
```

Under a saturated fleet (the shared vCPU budget is often full: `batch_no_capacity`
after the 600 s wait) launch in bounded passes and checkpoint between them:
`run ... --retry-failed --submit-only` with `--only-job` for at most 12 jobs ends
within an hour whatever the fleet does (2 concurrent submits, 600 s each); then
`collect --run-id <id> --grade`, commit the ledger and the grade manifests, and
start the next pass from the clean pushed commit. A pass that is not bounded
holds its receipts uncommitted for as long as the fleet stays full.

**The mapping.** A record written with `--supersedes` carries
`requalification` in its JSON twin (and a *Predecessor-to-successor mapping*
section in Markdown), built from the two records alone:

* both sides as recorded -- record id, pinned and runner-side PDK (a record
  written before runners stamped their PDK has its stamps read off the klt
  reports it committed, which for klt 0.5.0 is no stamp: `not-reported`, not
  a mismatch), simulation and grading commits, outcome totals;
* **held constant**, each item checked rather than asserted: decks (frozen,
  and how many jobs proved byte-identical), the `corners` / `grid` /
  `stimulus` / `grading` sections of the manifest against the predecessor's
  simulation commit, each request's `analysis` / `measurements` / `models` /
  `options` against the predecessor's committed request, and the commits that
  touched the checker since the predecessor's grading commit;
* a transition matrix, the points whose verdict changed, the points the
  successor did not grade (**lost**: counted and listed, never dropped, never
  read as agreement or change), physicality-flag changes, and per point both
  sides' measured values with their deltas.

The join is refused in either direction if the declared matrix differs, so
coverage is proven, not assumed. **Exceeded original tolerance** is `none`
for this experiment: the predecessor declares no numeric tolerance on any
measured value (an exploratory grid; no ratified brown-out envelope), so the
verdict transitions are the statement and the deltas are reported, not
judged. A record that supersedes a record with no `.json` twin is refused:
there is nothing to map against.

**A refused launch is not in flight.** A `--submit-only` launch the fleet
refused for capacity (klt 0.10 prints its error envelope on stderr and leaves
an empty receipt) names no job id: nothing runs on the fleet for it, so
`run --retry-failed` submits it again and archives the refusal as the job's
earlier attempt. A receipt that names no job id and carries no refusal
envelope is of unknown standing and still holds the retry.

The grid goes to the Spot fleet as `klt sim` requests; never hand-launch
`ngspice -b` loops. If a submit fails, the failure is recorded and the affected
points stay `NOT_COVERED`; there is no local fallback. Raw outputs live in the
git-ignored `sim/build/brownout-top/<run-id>/`; the committed evidence is the
record (`records/<id>.md` + `.json`), per-point logs with the exact input deck
(`corners/<id>/<request>/*.log`), change-triggered traces (`*.trace.csv.gz`),
the fleet reports and the request/netlist pairs (`netlist-snapshots/<id>/`).

Spec/design are never edited to improve results; a failing cell is evidence.

## Disposition of the PASS to FAIL point (issue #779)

The #680 re-qualification moved one graded point PASS to FAIL:
`recovery_v1.2_h0.0001_f2000_r100000` fs/-40 C/2.97 V. #779 disposes it
with live fleet runs. `experiment.json` `pass_to_fail_disposition`, and
the `klu` entry of `solver_variants`, were committed before any
submission under them, and nothing in them was selected from a graded
result. Every arm is one declared 9-point job of the fs corner
(`recovery_v1.2_h0.0001_f2000_r100000__fs_-40c-125c`), submitted with
`--only` / `--only-job`, `--allow-unprojected` on the cost basis the
manifest records, and `--wait-for-capacity 600`. Each record is a
companion: it supersedes nothing and grades 9 of the 945 points.

| arm | deck | `.options` line | record | fleet job | the point |
|---|---|---|---|---|---|
| deck repeat | predecessor's committed deck (`--decks-from 20261010-222529-41bde9f`) | `method=gear trtol=50` | `20261223-134619-fa83ed73` | `klt-sim-8da4b3d167a3`, 86 s | **FAIL, reproduced**: the successor's three codes; every graded quantity equal to the successor's to the last digit |
| current design, default deck | this tree | `method=gear trtol=50` | `20261223-134010-9584b7e1` (with `20261223-134303-9584b7e1-correction`) | `klt-sim-18ca6450f175`, 92 s | NONPHYSICAL: supply current reversed at baseline and at the end; `temp_core` nodes out of the rails before the dip |
| current design, `klu` | this tree | `method=gear trtol=50 klu` | `20261223-134404-d67b4083` | `klt-sim-fc823011862c`, 262 s | NONPHYSICAL: supply current reversed at the end; no node out of the rails |
| current design, `reltol2e-4` (conditional arm) | this tree | `method=gear trtol=50 reltol=2e-4` | `20261223-141114-948e0e79` | `klt-sim-03a8f4758125`, 535 s | NONPHYSICAL: supply current reversed at the end; `temp_core` nodes out of the rails after the dip |
| current design, `reltol2e-4-klu` (on record, #153) | this tree | `method=gear trtol=50 reltol=2e-4 klu` | `20261222-003433-74d42b71` | `klt-sim-5d42ec47e738`, 517 s | NONPHYSICAL: supply current reversed at the end; no node out of the rails |

How to read it:

* **The FAIL reproduces on the same deck.** The successor ran the
  predecessor's committed decks at the current pin; an independent fleet
  run of that deck grades the point FAIL again, with the same three codes
  (`reassert_chatter`, `reassert_after_recovery`, `premature_release`),
  and every quantity the checker reads equals the successor's to the last
  digit over the same 14,519 samples. All 9 points of the job carry the
  successor's verdict. The FAIL is stable on that deck at this pin. The
  predecessor's PASS (ngspice-46, the old pin) is reproduced by no run,
  so the predecessor-to-successor move belongs to the runner side as a
  whole (pin, simulator, runner) and is not attributed to one of them.
* **The current design is unknown at this point, with the settings
  tried.** All four cells of the tolerance x linear-solver pair around the
  default deck leave it NONPHYSICAL, each in a different way (table).
  A NONPHYSICAL point is unknown, not passing and not failing. In all
  four landings the checker's ungraded count is one RESETn fall near
  10.305 ms with VDD near 2.36 V and one rise near 14.32 ms; none is
  graded, so no behaviour is claimed for the current design at this point.
  The declared rule stops here: no further variant is declared inside
  this disposition.
* **What else the jobs show.** At this corner the linear solver and the
  tolerance each move verdicts on the current design: `klu` lands 4 of the
  default deck's 6 NONPHYSICAL points PASS and keeps its 3 PASS points;
  `reltol2e-4` lands 2 PASS, turns 2 of the 3 PASS points NONPHYSICAL and
  leaves one ERROR. One corner and four settings: a PASS under one setting
  does not resolve a FAIL under another, and nothing here is shown to be
  an artifact in general.
* **Launch history.** Three submits of this disposition (the deck
  repeat's first, and the first two of the tolerance arm) were refused
  with `batch_launch_credentials` before any instance existed: klt had
  uploaded the job's inputs and `job.json`, then
  `batch-fleet-provision.sh launch` failed on an instance-metadata
  timeout. Each staged job is recorded as abandoned in its run's launch
  ledger, tied to its attempt by the job id in the attempt's own
  `klt.stderr` and by its upload time inside the attempt
  (`adopt --abandon --lost-attempt`), and the declared job was submitted
  again with `run --retry-failed`. The launch that carried the tolerance
  arm set `AWS_METADATA_SERVICE_TIMEOUT=10` and
  `AWS_METADATA_SERVICE_NUM_ATTEMPTS=10` in the client's own environment;
  that reaches the client's credential lookup and no simulated deck. No
  point ran locally and nothing was submitted outside the fleet.
* None of this is a ratified bound, and no gf180mcu number is used.

## Records

| Record | What it is |
|---|---|
| `records/20261010-130609-db29746-fleet-timeout.md` | First submission (`fleet1`, the 30-request manifest at `db29746`). Two jobs hit the 3600 s timeout with 0/45 usable corners each, and the attempt was abandoned. Not a result. |
| `records/20261010-222529-41bde9f.md` (+ `.json`) | Declared 945-point grid, simulated at `bcf00bf` (21 fleet jobs) and graded at `41bde9f`. Deck inputs are identical between the two commits, and every submitted netlist's sha256 matches its fleet report. **PASS 267, FAIL 5, NONPHYSICAL 673, ERROR 0, UNRESOLVED 0, NOT_COVERED 0.** |
| `records/20261010-222928-0265c45-checker-selftest.md` | Checker self-test: 16/16 synthetic cases give the expected verdict. |
| `records/20261011-214916-183a3fc.md` (+ `.json`) | #153 tightened-solver (`reltol2e-4`) **pilot**, a companion of `20261010-222529-41bde9f`. It is not the re-grade. Two pilot requests (`control`, `cube_v1.2_h0.0001_f50000_r10000`; jobs `klt-sim-c3ba332c37d3`, `klt-sim-fd2409da90fb`) hit the fleet's enforced 3600 s whole-job limit, and klt discarded every corner. Each request was first refused 5 times at the shared fleet's concurrency cap. The cost rule held the other 19 requests back. **ERROR 90, NOT_COVERED 855; no tightened point graded.** The per-point comparison covers all 945 points. |
| `records/20261012-015426-2af9353-klu-pilot-timeout.md` | The two `reltol2e-4-klu` 45-point pilot jobs (`klt-sim-b97aa43a40fe`, `klt-sim-51ab91d6e2e6`), written up on 2026-12-06 from the builder's report on #153. Both hit the 3600 s limit with 0 / 45 corners. Not graded and not a result. No snapshot exists and the fleet no longer holds either job. |
| `records/20261207-171525-6cb5dd6c.md` (+ `.json`) | #153 `reltol2e-4-klu` **pilot stage** (Progress item 2), companion of `20261010-222529-41bde9f`. The three declared single-group pilot jobs (`control__tt_-40c` `klt-sim-91dac7423753` 139 s, `cube_v1.2_h0.0001_f50000_r10000__tt_27c` `klt-sim-842feeea6ef0` 285 s, `recovery_v1.2_h0.0001_f2000_r100000__tt_-40c` `klt-sim-304b8d5271c3` 163 s) all returned inside the 3600 s limit. **PASS 4, NONPHYSICAL 4, ERROR 1 of 9 points graded; 936 NOT_COVERED.** Not the re-grade: the projection from these corners (ratio x1.30, 7 runners, 32 s overhead) puts every declared 3-group job under the limit (largest 1390 s). The jobs were launched from `b8e3aef2` on another host and attached here by id; the one ERROR is the 1.44 GB `waveform.raw` over klt's default 1 GiB cap (`tightened_rerun.waveform_cap`). |
| `records/20261219-194845-4bba507a-checker-selftest.md` (+ `.json`) | Checker self-test re-run at the build base and mapped case by case against `20261010-222928-0265c45-checker-selftest`, which it supersedes: **16/16 cases with the predecessor's verdict, PASS**, no simulation. The #680 re-qualification's simulation-free successor; the grid's successor record is `20261219-232558-c2e378a1` (next row). |
| `records/20261219-232558-c2e378a1.md` (+ `.json`) | #680 default-deck **re-qualification** under open_pdks f6eeac7, supersedes `20261010-222529-41bde9f`: the predecessor's committed decks byte-for-byte (22 of the 22 launched jobs), every reporting runner stamped the pin (`fleet_matches_pin: match`). **PASS 78, FAIL 3, NONPHYSICAL 96 of 177 points graded; 768 NOT_COVERED** (the fleet's shared vCPU budget: 24 launches refused `batch_no_capacity` after the 600 s wait). Over the 177 points graded on both sides: 24 verdict changes (15 PASS to NONPHYSICAL, 7 NONPHYSICAL to PASS, 2 FAIL to NONPHYSICAL), no PASS/FAIL change, and no tolerance declared. A partial successor of the 108-job grid: the other 86 jobs are launched by the same command (see "Re-qualifying under a new PDK pin") and recorded as a further record superseding the same predecessor. |
| `records/20261222-003433-74d42b71.md` (+ `.json`) | #153 `reltol2e-4-klu` **companion record** (Progress item 3), companion of `20261010-222529-41bde9f`: all 108 declared jobs of the 21 requests on the batch fleet, 945 of 945 points accounted for (the 673 source-NONPHYSICAL targets and the 272 source-physical controls, request tag and PVT identity unchanged). **PASS 346, FAIL 0, NONPHYSICAL 597, ERROR 2, UNRESOLVED 0, NOT_COVERED 0.** Targets: 199 PASS, 473 NONPHYSICAL, 1 ERROR. Controls: 143 PASS, 123 PASS to NONPHYSICAL, 4 FAIL to PASS, 1 FAIL to NONPHYSICAL, 1 ERROR. The two ERROR points are `waveform_too_large` (one over klt's default 1 GiB cap, one over the declared 4 GiB cap). One job was Spot-reclaimed and submitted again (`klt-sim-f436895ee85c` -> `klt-sim-a68494bc96c1`). The per-point default-vs-tightened comparison is in the record, but it compares two (circuit, solver) pairs, not two solver settings: the source record was submitted from `bcf00bf9` and this run was first submitted from `b8e3aef2` (its four later submits, `c913bb71`, `e6f940dd`, `f931f9b7` and `e13cac3b`, have tracked deck inputs identical to the first), and five deck inputs differ between those two submit commits (`design/netlist/bias_core.spice`, `por_output_chain.spice` and `temp_por_top.spice` for the #455 `bias_core` OK-detector redesign, and `sim/pdk.json` / `sim/spiceinit` for the `open_pdks` `f6eeac7` re-pin; commits `bf125674`, `4a0deb8a`, `50e1d37f`, `c4d7a4db`, `686a1a52`, `3f6adb44`). The ngspice and runner versions differ between the arms too (ngspice 46 against 47). Each per-point delta is a joint effect of those changes, and the record cannot identify the cause of any individual verdict change; see the reading guide below. |
| `records/20261223-105019-c45dd46b.md` (+ `.json`) | #680 default-deck **re-qualification, complete**, under open_pdks f6eeac7; supersedes `20261010-222529-41bde9f` and completes the partial record `20261219-232558-c2e378a1` (same run, its 22 jobs included). The predecessor's committed decks byte-for-byte on all 108 declared jobs, every runner stamped the pin (`fleet_matches_pin: match`). **PASS 279, FAIL 6, NONPHYSICAL 660, ERROR 0, UNRESOLVED 0, NOT_COVERED 0.** 122 verdict changes of 945: 65 NONPHYSICAL to PASS, 52 PASS to NONPHYSICAL, 2 FAIL to NONPHYSICAL, 2 NONPHYSICAL to FAIL, and **one PASS to FAIL** (`recovery_v1.2_h0.0001_f2000_r100000` fs/-40 C/2.97 V: RESETn releases early and asserts again). No tolerance is declared, so none is exceeded. The simulator moved too (ngspice-46 to ngspice-47), so the changes are not attributable to the pin alone. **Two lost submits of this run are unresolved** (ledger seq 118 and 119, amended 2026-12-23): no record ties a fleet job to either submission, so whether either left a job on the fleet is not known; the links to the staged jobs that were abandoned were withdrawn (seq 469, 470). The 18 points of those two declared jobs are graded from the replacement launches' own reports. |
| `records/20261223-134010-9584b7e1.md` (+ `.json`) | #779 disposition arm: **current design, default deck**, the fs corner of `recovery_v1.2_h0.0001_f2000_r100000` as one 9-point fleet job (`klt-sim-18ca6450f175`, 92 s). **PASS 3, NONPHYSICAL 6; 936 NOT_COVERED.** The PASS to FAIL point is NONPHYSICAL: supply current reversed at baseline and at the end, `temp_core` nodes out of the rails before the dip. Against the successor record, each of its three physical points at this corner is NONPHYSICAL and three of its NONPHYSICAL points (125 C) are PASS. Cite it with the correction in the next row. |
| `records/20261223-134303-9584b7e1-correction.md` | Hand-written correction of the previous record's notes: the point's settled supply current at baseline is -4.67 mA, not the -46.7 uA the notes print; the record's own per-point data was right. No measurement changes. |
| `records/20261223-134404-d67b4083.md` (+ `.json`) | #779 disposition arm: **current design, `klu` alone**, the same 9-point job (`klt-sim-fc823011862c`, 262 s; KLU announced in all 9 point logs). **PASS 7, NONPHYSICAL 2; 936 NOT_COVERED.** Against the default-deck record of the same corner, 4 of its 6 NONPHYSICAL points are PASS and its 3 PASS points stay PASS. The PASS to FAIL point is still NONPHYSICAL: supply current reversed at the end, no node out of the rails. |
| `records/20261223-134619-fa83ed73.md` (+ `.json`) | #779 disposition arm: **deck repeat**, the predecessor's committed deck byte for byte through `--decks-from` (`klt-sim-8da4b3d167a3`, 86 s). **FAIL 1, PASS 2, NONPHYSICAL 6; 936 NOT_COVERED.** The PASS to FAIL point reproduces with the successor's three codes, and every graded quantity equals the successor's to the last digit; the comparison records no verdict change. The launch ledger holds a refused submit (`batch_launch_credentials`), the staged job's abandonment and the launch. |
| `records/20261223-141114-948e0e79.md` (+ `.json`) | #779 disposition arm, run under the declared condition (both current-design arms left the point NONPHYSICAL): **current design, `reltol2e-4` alone**, the same 9-point job (`klt-sim-03a8f4758125`, 535 s). **PASS 2, NONPHYSICAL 6, ERROR 1; 936 NOT_COVERED.** The ERROR is `fs_125c_3.30v` (`waveform_too_large`: a 2.11 GB rawfile over klt's default 1 GiB cap; this variant carries no cap). The PASS to FAIL point is NONPHYSICAL: supply current reversed at the end, `temp_core` nodes out of the rails after the dip. The launch ledger holds two refused submits, two abandonments, the launch and the collection. |

How to read the graded record:

* **NONPHYSICAL is the majority.** It mostly comes from temp_core-side nodes at impossible voltages and the supply current reversing, the same signature as the as-drawn supply-ramp record. The grid used the default solver tolerances, so those cells are **unknown**, not passing. The 50 kV/s falls to 1.2 V and 0.4 V have **no physical point at all** (270/270 NONPHYSICAL). The tightened-solver companion record is `records/20261222-003433-74d42b71.md` (reading guide below).
* **The five FAILs are physical and kept with traces.**
  * Fast 100 kV/s recovery at -40 C (tt 2.97 V, tt 3.30 V, ff 2.97 V): RESETn rides VDD above V_IH for a few microseconds while POR_RAW is still low, then re-asserts.
  * Shallow 2.0 V dip at 50 kV/s, tt/27 C/2.97 V (two holds): the first assertion begins only after VDD has recovered.
* Across the 221 physical points where RESETn asserted, VDD at assertion ranged from 0.36 to 1.00 x the starting supply (median 0.74), and no assertion was rail-limited. Release came a median 2.3 ms after VDD recovered (max 4.0 ms).
* None of this is a ratified bound, and no gf180mcu number is used.

How to read the #153 tightened pilot (`20261011-214916-183a3fc`):

* **It does not change what is known.** The 673 default-deck NONPHYSICAL points are still unknown. No tightened point was graded.
* **Cost is the blocker.** The tightened deck is much slower on the fleet. Both pilot jobs timed out at 3600 s, against 450 s and 1402 s on the default deck, so the ratio is at least x8 on whole-job time. A local single-corner timing probe (the fleet-equivalent SPARSE solver, ff / 125 C / 2.97 V `control`) took 389 s against 19 s on the default deck, about x20. Projected against the 3600 s limit, all 21 requests exceed it.
* The fleet runner ignores `options.ngspice_init`, so every fleet run so far, default and tightened, used ngspice's SPARSE solver rather than the KLU that `sim/spiceinit` selects.
* **Decision (declared 2026-10-12 in `experiment.json` `tightened_rerun.variant_decision`)**: continue as `reltol2e-4-klu` — same `reltol=2e-4`, plus `klu` carried on the declared `.options` line. One corner per job was rejected (45x the jobs against a shared, contended fleet), a longer job limit is not available to this repo (the runner ignores the request's `timeout_s`), and a looser tolerance was rejected (`reltol=2e-4` is the value #150 derived; loosening is more likely to land nonphysical). The re-pilot must re-earn the cost projection under the enforced 3600 s limit before the remaining requests are submitted.

How to read the #153 tightened companion record (`20261222-003433-74d42b71`):

* **It compares two (circuit, solver) pairs, not two solver settings, and it does not replace the default deck.** Every declared point was simulated on the batch fleet with `.options method=gear trtol=50 reltol=2e-4 klu` and graded from stored grade caches made as each job was collected; those caches record no checker revision, so which `brownout_checker.py` revision graded them is unknown (the record-writing commit does not identify it). The default-deck record `20261010-222529-41bde9f` stands as it is. ngspice announced KLU on the runner in all 945 point logs. But the circuit and PDK pin moved between the two arms: the source record was submitted from `bcf00bf9` and this run was first submitted from `b8e3aef2` (its four later submits, `c913bb71`, `e6f940dd`, `f931f9b7` and `e13cac3b`, have tracked deck inputs identical to the first), and five deck inputs differ between those two submit commits (`design/netlist/bias_core.spice`, `por_output_chain.spice` and `temp_por_top.spice` for the #455 `bias_core` OK-detector redesign, and `sim/pdk.json` / `sim/spiceinit` for the `open_pdks` `f6eeac7` re-pin; commits `bf125674`, `4a0deb8a`, `50e1d37f`, `c4d7a4db`, `686a1a52`, `3f6adb44`). The fleet tools also differ: the point logs report ngspice 46 for all 945 default-arm points and ngspice 47 for all 945 tightened-arm points, and the runner `klt` was 0.5.0 (21 jobs) for the default arm against 0.10.0 (105 jobs) and 0.9.0 (3 jobs) for the tightened arm (record `comparison.fleet_tools`). So every per-point delta below is a joint effect of the solver options, the #455 `bias_core` change, the PDK/spiceinit re-pin and the tool versions, and the control arm does not isolate the solver. These data cannot identify the cause of any individual verdict change. The record's `source_deck_drift` and `fleet_tools` objects state all of this.
* **Every declared point is accounted for.** 108 declared jobs, all collected and graded; PASS 346, FAIL 0, NONPHYSICAL 597, ERROR 2, UNRESOLVED 0, NOT_COVERED 0. No launch was refused, no job hit the 3600 s limit, and one Spot-reclaimed job was submitted again (`klt-sim-f436895ee85c` -> `klt-sim-a68494bc96c1`).
* **The tightened deck resolves just under a third of the targets.** Of the 673 default-deck NONPHYSICAL points, 199 come back PASS and 473 stay NONPHYSICAL (1 is ERROR). Those 473 are on the nonphysical branch under both arms, so the branch is not only a default-tolerance artifact. The 199 that come back PASS do so under the tightened solver **and** the changed circuit and PDK pin; this record does not attribute them to the solver alone.
* **The controls do not all agree, in both directions.** Of the 272 default-deck PASS/FAIL points, 143 stay PASS, 123 go PASS to NONPHYSICAL, and the five default-deck FAILs go 4 to PASS and 1 to NONPHYSICAL (1 control is ERROR). No point FAILs on the tightened deck. Both outcomes are kept (`tightened_rerun.control_policy`); the record does not say which deck is right at a point where they disagree, and a FAIL that becomes PASS under one solver setting is not a resolution of that FAIL. These control moves are also joint effects (solver options, circuit, PDK pin and tool versions): a changed circuit moves controls too, so the 47 % of controls that change cannot be read as the solver's effect alone.
* **The 50 kV/s falls to 1.2 V and 0.4 V still have no physical point**: 269 NONPHYSICAL and 1 ERROR of 270 under the tightened deck. The brown-out behavior of those cells remains unknown under either deck.
* **Two points are ERROR, not graded** (`waveform_too_large`): `cube_v1.2_h0.0001_f50000_r10000` tt/27 C/3.63 V (1.44 GB rawfile over klt's default 1 GiB cap, a pilot job) and `control` tt/125 C/2.97 V (4.63 GB rawfile over the declared 4 GiB cap). Both are counted, not dropped; the cap is not raised again inside a run.
* **The signature of the remaining NONPHYSICAL points is the default deck's**: bias_core and temp_core nodes outside the declared window (most often `v(xdut.xtemp.nb)` and `v(xdut.xbias.na)`), with the settled supply current reversed at 252 points.
* None of this is a ratified bound, and no gf180mcu number is used.
