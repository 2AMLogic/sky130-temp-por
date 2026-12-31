# Work Log

Chronological record of recently merged pull requests and closed issues. This file is maintained by the Loom Guide role.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)
- [2026-08](work_log/WORK_LOG_2026-08.md)

## Entries

### 2026-12-31

- **PR #872**: spec: ratify DR-005 via the two-key ceremony, pad load at 1 GΩ on PTAT
- **PR #858**: spec: ratify DR-004 for POR hysteresis only, via the two-key ceremony (no numeric limit released)
- **Issue #137** (closed): Run the two-key ratification ceremony on DR-005 (DR-004 done in #858)

### 2026-12-30

- **PR #870**: Keep block-scalar indentation in the local self-checks runner
- **Issue #849** (closed): Replace the local self-checks YAML parser with one runner shared by GitHub Actions and npm
- **PR #868**: sim(chop-offset): complete static vs clocked comparison, sf/3.30 V/-40 C clocked (#865)
- **PR #866**: sim(chop-offset): static vs clocked residual offset on the current circuit, with measured draw identity
- **PR #472**: sim: chop-degen temp_core variant + measured chopper residual offset (DR-007 item 1)
- **Issue #867** (closed): Clock the chop-degen residual at the current static worst point (sf / 3.30 V / -40 C)
- **Issue #865** (closed): Compare clocked and static temp_core residual offset on the current circuit
- **Issue #461** (closed): temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456)

### 2026-12-29

- **PR #864**: chore(loom): resync installed Loom to v0.20.203
- **PR #861**: chore(loom): resync installed Loom to v0.20.200

### 2026-12-28

- **PR #860**: chore(loom): resync installed Loom to v0.20.199
- **PR #859**: chore(loom): resync installed Loom to v0.20.196

### 2026-12-27

- **PR #857**: chore(signoff): migrate item 9 to mergeable per-file attestation records; pin klt to the --records build (#399)
- **Issue #399** (closed): Migrate item 9 to mergeable per-file attestation records
- **PR #855**: chore(loom): resync installed Loom to v0.20.192
- **PR #854**: refactor(sim): grade the report corner-run already validated (#850)
- **PR #853**: refactor(pex): read each declared one-corner request once in the partial PEX replay (#851)
- **PR #852**: tooling(pex): one live, CI-tested copy of the reltol=1e-4 fleet helpers, taking the window's record, scratch and client pin as parameters (#845)
- **PR #848**: tooling(pex): one live, CI-tested copy of the reltol=1e-4 submit-window harness, pointed at a record instead of copied into it (#845)
- **PR #847**: refactor(sim): record the brown-out collection event from one report text (#846)
- **PR #844**: docs(pex): seventh reltol=1e-4 submit window: 0 of 90 units ran; 28 one-corner requests added for the sustained_release corners, and the ledger's four armed holds named (#454)
- **Issue #850** (closed): Grade the report corner-run already validated
- **Issue #851** (closed): Read each one-corner request once in the partial PEX replay
- **Issue #845** (closed): Stop copying the reltol submit-window harness into each new pex record: keep one live, CI-tested copy
- **Issue #846** (closed): Remove the temporary report file from brown-out ledger collection

### 2026-12-26

- **PR #841**: docs(pex): sixth reltol=1e-4 submit window: 18 of 90 units ran; the tighter tolerance splits the 8 extracted legs measured (4 hold, 2 re-assert, 2 do not release) (#454)
- **PR #843**: refactor(sim): judge each glitch rerun decision on one parsed report (#842)
- **Issue #842** (closed): Use one parsed report per glitch rerun decision
- **PR #839**: docs(pex): fifth reltol=1e-4 submit window: 4 of 90 units ran, all schematic; thirteen one-corner requests for the uic-failing corners (#454)
- **PR #838**: refactor(sim): read each fleet report once for interruption and job attribution (#833)
- **PR #837**: refactor(sim): index each variant's points once per glitch-solver disposition table (#836)
- **PR #824**: glitch-top: tightened-tolerance re-run of the 53 unresolved points (#811)
- **PR #825**: docs(pex): fourth reltol=1e-4 submit window: sf/3.630V/125C extracted recovers, two always-failing corners do not (#454)
- **PR #835**: chore(loom): resync installed Loom to v0.20.187
- **PR #827**: sim(iq-top): physical-start pair over all 45 corners and the ramp-rate diagnostic (#619)
- **PR #834**: sim(brownout-top,glitch-top): build the shared trace columns once
- **PR #832**: refactor(yield): share the draw traversal between the POR yield builders
- **PR #831**: refactor(sim): share one corner-diagnostic check across retry, replay and grading (#828)
- **PR #830**: refactor(sim): take the stop-time bracket from the crop in one lookup (#829)
- **PR #822**: sim(iq-top): keep every cited node and exit sample in the stored traces (#821)
- **PR #818**: sim(iq-top): run the E12c physical-start diagnostic on the fleet; 12 of 18 corners recover
- **PR #820**: docs(pex): third reltol=1e-4 submit window: 7 of 90 units ran, sf/3.630V/-40C extracted recovers (#454)
- **PR #819**: chore(loom): resync installed Loom to v0.20.186
- **Issue #833** (closed): Read each fleet report once for interruption and job attribution
- **Issue #836** (closed): Index glitch solver results once per variant when building the disposition table
- **Issue #811** (closed): Re-run the 53 unresolved glitch-top points at tighter solver tolerance
- **Issue #619** (closed): iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6)
- **Issue #826** (closed): Share the common brown-out and glitch trace columns
- **Issue #823** (closed): Share draw parsing between the POR yield sample builders
- **Issue #828** (closed): Share the fleet corner-diagnostic check across retry, replay and grading
- **Issue #829** (closed): Use one stop-time bracket in the supply-ramp release-delay diagnosis
- **Issue #821** (closed): iq-top: committed traces drop nodes and onset samples that the records cite

### 2026-12-25

- **PR #817**: chore(loom): resync installed Loom to v0.20.184
- **PR #816**: sim(temp-core-startup-solver): remove the finished ruling-disposition writer
- **PR #815**: refactor(sim): refuse an older iq-top record combined with its own run, instead of matching refusals by wording
- **Issue #770** (closed): Remove the finished ruling-disposition writer in temp-core-startup-solver, and keep the test that checks its two records
- **Issue #771** (closed): iq-top assemble: refuse an older record combined with its own run, instead of matching their refusals by wording
- **PR #813**: sim(supply-ramp): declare the endpoint retry and discharged-start matrix (#810)
- **Issue #810** (closed): Resolve the four cold-start endpoints of temp_por_top that DR-013 leaves open
- **Issue #766** (closed): [title redacted]

### 2026-12-24

- **PR #809**: sim(thresholds): build the MC record's fleet PDK list with mc_runner_pdks
- **PR #806**: docs(pex): record the second reltol=1e-4 submit window, refused by the batch fleet's admission ledger
- **PR #805**: chore(loom): resync installed Loom to v0.20.176
- **PR #804**: feat(pex): add reltol=1e-4 ramp grid inputs, pre-flight, fleet record
- **Issue #808** (closed): por-comparator-thresholds: build the MC record's fleet PDK list with mc_runner_pdks, which only its test calls today
- **Issue #634** (closed): Route the iq-total physical-start run to a broker-enabled batch submit worker

### 2026-12-23

- **PR #798**: feat(pex): record the discharged-node (uic) block ramp grid
- **PR #799**: docs: correct 32-pair agreement claim in characterization report
- **Issue #793** (closed): docs: characterization report 3.1.1.2 overstates campaign/control digit agreement by one pair
- **Issue #800** (closed): docs: 3.1.1.2's 1.8e-07 relative figure is the JSON-precision difference, not that of the two values quoted beside it
- **PR #796**: feat(sim): row-tagged DR-003 endpoint envelope on the assembled block
- **PR #795**: feat(sim): klt-graded cold-start row check for the POR signal path
- **Issue #612** (closed): Extend the operating-temperature and supply row checks beyond bias_core: row-tagged benches for temp_core, por_comparator and temp_por_top at the range endpoints
- **Issue #616** (closed): Verify as-drawn temp_por_top startup and RESETn release at the DR-003 endpoints
- **Issue #614** (closed): Check the DR-003 range endpoints through the real-bias POR comparator and output chain
- **PR #763**: Bump Repo Skills 0.29.20 -> 0.29.29
- **PR #791**: test(ci): re-derive the fixed-seed PEX record in self-checks
- **PR #790**: feat(sim): declare and run the sensor's DR-003 endpoint row check
- **Issue #789** (closed): ci: run the fixed-seed PEX record's compare_seed.py checks in self-checks.yml
- **Issue #615** (closed): Verify sensor startup at the DR-003 endpoints for both EN orderings
- **PR #786**: feat(pex): record the fixed-seed block PEX ramp grid
- **Issue #618** (closed): Rule on the por-iq quoting condition and the temp-iq definition, then measure por-iq in that state (reopens DR-006 TBD-4/TBD-5)
- **Issue #605** (closed): Declare the ratified operating-temperature and supply rows in a klt sim request with limits + spec_row so items 5 and 8 can cite an envelope
- **PR #783**: feat(pex): record the block PEX grid on the hvi-marked top
- **PR #784**: docs(sim): dispose the brown-out PASS to FAIL point with fleet runs
- **PR #782**: docs: record old-pin item 5 envelope citations as an exception
- **PR #781**: docs(sim): repair record link and add three experiment-table rows
- **PR #777**: feat: draw the 5 V hvi marker across the layout and recompose the top
- **PR #775**: fix(sim): keep klt stderr as written when a submit is interrupted
- **PR #776**: docs(characterization): cite current-pin records and label old-pin history
- **Issue #779** (closed): brownout-top: disposition the one PASS to FAIL point in the f6eeac7 re-qualification (fs/-40C/2.97V, 100 kV/s recovery)
- **Issue #780** (closed): signoff: nine cited item 5 envelopes are on the old PDK pin; decide how to cite store-only successors
- **Issue #778** (closed): docs(sim): fix broken record path and add missing experiment-table rows
- **Issue #467** (closed): Re-render the 5 V layout cells with their hvi marker at the current klt pin, then recompose bias_core and temp_por_top
- **Issue #189** (closed): Re-qualify cited sky130 evidence under open_pdks f6eeac7 (split from #188)
- **Issue #773** (closed): sim: keep klt's stderr as it is written, so an interrupted submit still names its fleet job
- **Issue #683** (closed): Reconcile characterization and signoff citations after PDK re-qualification
- **PR #772**: feat(sim): complete the brown-out re-qualification on the new PDK pin
- **PR #769**: refactor: stage IQ klt reports and refusals through one function
- **PR #691**: feat(sim): re-qualify brownout record on frozen decks, point by point
- **Issue #680** (closed): Re-qualify brownout campaign under open_pdks f6eeac7
- **Issue #733** (closed): Consolidate IQ campaign and sensitivity refusal-artifact staging
- **Issue #679** (closed): Re-qualify whole-block IQ and solver sensitivity under open_pdks f6eeac7

### 2026-12-22

- **PR #764**: chore(loom): resync installed Loom to v0.20.165
- **PR #761**: chore(loom): resync installed Loom to v0.20.164
- **PR #760**: chore: run self-check test files by discovery, not one step each
- **PR #758**: fix(sim): bind every mc run to its plan, refuse an unbound retry
- **Issue #759** (closed): Run test files by discovery in self-checks.yml instead of one hand-written step each (3 test files currently unrun)
- **Issue #756** (closed): Retry of an mc run with no bound run.json falls back to manifest defaults
- **PR #667**: sim(brownout-top): record the reltol2e-4-klu tightened companion re-run (108 fleet jobs, 945 points)
- **PR #755**: feat: re-measure POR rising-threshold yield at N=1000 with a control
- **Issue #153** (closed): brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run
- **Issue #749** (closed): Measure per-corner POR rising-threshold yield with sufficient draws and a seeded negative control

### 2026-12-21

- **PR #754**: feat(pex): add RESETn release-stability rows to the block ramp harness
- **PR #751**: refactor(sim): centralize the frozen request digest in the re-assertion diagnosis runner
- **Issue #748** (closed): Detect RESETn re-assertion after the first crossing in block PEX ramp measurements
- **Issue #747** (closed): Centralize the frozen request digest in the supply-ramp re-assertion runner
- **PR #750**: docs: refresh the roadmap to 2026-12-21
- **PR #745**: test(sim): pin the supply-ramp re-qualification evidence chain
- **Issue #688** (closed): temp-core-startup-solver: record the accepted EN-delayed trtol7 evidence gap in both chains
- **Issue #677** (closed): Re-qualify supply-ramp campaigns under open_pdks f6eeac7
- **PR #743**: feat(sim): grade the two oversized-waveform re-assertion diagnosis cases and reuse the eleven published grades
- **PR #722**: feat(sim): diagnose the supply-ramp release-delay excursion across PDK pins and ngspice majors
- **PR #744**: docs(sim): append the ruling's disposition to both solver chains
- **Issue #724** (closed): Grade the two ungraded re-assertion diagnosis cases (waveform_too_large) from PR #723
- **Issue #710** (closed): supply-ramp r500000 fs/-40C/3.30V release-delay ratio x1.2555 exceeds the 1.25 band after re-qualification (PR #705)
- **Issue #89** (closed): Guard decision: keep blocking gh api body=@path literal misuse
- **PR #740**: feat(sim): name ungraded diagnosis cases in absent_coverage
- **PR #723**: feat(sim): complete the fleet-refused supply-ramp replays and resolve the re-assertion diagnosis under open_pdks f6eeac7
- **PR #738**: refactor(sim): submit the deck the diagnosis runner already checked
- **Issue #739** (closed): Disclose ungraded diagnosis cases in a record's own absent_coverage section
- **Issue #741** (closed): restore crashes on an unreadable report.json instead of skipping the job
- **Issue #706** (closed): Complete the fleet-refused supply-ramp re-qualification submits (r500, r50000, re-assertion diagnosis)
- **Issue #303** (closed): Gate items 1 and 9 with klt's own local_only attestation check instead of the repo's re-hasher
- **Issue #521** (closed): Measure the 45-corner PEX ramp grid with per-rail RESETn thresholds and compare group-A recovery
- **Issue #736** (closed): Submit the deck already verified by the supply-ramp diagnosis runner

### 2026-12-20

- **PR #711**: feat(sim): recover iq E12 evidence from kept fleet rawfiles and jobs
- **PR #735**: refactor(sim): one locked collect sequence for both glitch runners
- **PR #731**: refactor(sim): resolve each glitch solver archive once per launch
- **PR #730**: refactor(sim): reuse the matched deck when adopting brownout jobs
- **PR #732**: refactor(sim): assemble frozen decks once per case; re-attest item 9
- **PR #726**: refactor(sim): share the archived-request diff between glitch runners
- **PR #716**: feat(sim): target one solver corner on the fleet and record the retry
- **PR #719**: test: consolidate duplicated sim/bin test helpers into klt_fixture
- **PR #720**: fix(sim): interpolate record id in diagnosis provenance header
- **PR #703**: feat(sim): re-qualify comparator threshold records under the pinned PDK via archived-deck replay
- **PR #705**: feat(sim): re-qualify supply-ramp campaigns under open_pdks f6eeac7
- **PR #715**: docs(sim): dispose the glitch-top verdict moves with a live solver sweep
- **PR #713**: sim(temp-core-startup-solver): close both re-qualification evidence gaps
- **PR #714**: refactor: remove single-report grading adapter from corner-run
- **PR #708**: refactor(sim): share stored-trace agreement check between recorders
- **Issue #734** (closed): Share the lock-protected glitch collection policy between runners
- **Issue #728** (closed): Reuse the validated glitch solver archive across launch units
- **Issue #729** (closed): Reuse the matched request deck when adopting brownout fleet jobs
- **Issue #727** (closed): Reuse frozen deck assembly when recording supply-ramp re-assertion diagnoses
- **Issue #725** (closed): Share the archived-request comparison between glitch runners
- **Issue #717** (closed): Consolidate duplicated test helpers (load, make_pdk, fake_netlist) in sim/bin suites
- **Issue #718** (closed): Fix literal record ID in historical supply-ramp diagnosis provenance header
- **Issue #678** (closed): Re-qualify comparator threshold campaigns under open_pdks f6eeac7
- **Issue #698** (closed): glitch-top: verdict sets move between PASS and NONPHYSICAL in the f6eeac7 like-for-like successors; one PASS point FAILs with reassert_after_recovery
- **Issue #712** (closed): Remove the test-only single-report adapter from corner-run
- **Issue #707** (closed): Share the supply-ramp stored-trace agreement check
- **PR #701**: docs: disposition DC-sweep landings in accuracy-MC successor records
- **PR #702**: fix(sim): give a one-draw compare corner no worst-case temperature
- **PR #699**: test(sim): re-qualify glitch-top records under open_pdks f6eeac7
- **PR #697**: test(sim): re-qualify temp-core accuracy Monte Carlo on the new pin
- **PR #687**: sim(temp-core-startup-solver): re-qualify the solver sweep under open_pdks f6eeac7 on the historical DUT
- **Issue #696** (closed): temp_core accuracy Monte Carlo: the f6eeac7 successors lose the tt_3.63V nominal to a non-physical DC landing and add an sf_3.30V off-branch cluster; disposition the DC-sweep landings
- **Issue #700** (closed): Fix undefined worst-case temperature for single-draw accuracy MC comparison corners
- **Issue #681** (closed): Re-qualify glitch injection campaign under open_pdks f6eeac7
- **Issue #682** (closed): Re-qualify temp-core accuracy Monte Carlo under open_pdks f6eeac7
- **Issue #675** (closed): Re-qualify temp-core startup solver variants under open_pdks f6eeac7
- **PR #694**: docs: disposition temp_core startup FAILs at the current PDK pin
- **Issue #690** (closed): temp_core startup: 15 corners land non-physical in the f6eeac7 successor records; disposition the new FAIL sets

### 2026-12-19

- **PR #689**: sim(iq-top): re-qualify Iq campaign and solver-sensitivity evidence under the pinned PDK
- **PR #692**: test(sim): re-qualify temp-core startup records under open_pdks f6eeac7
- **PR #685**: test(sim): re-qualify bias-core records under open_pdks f6eeac7
- **Issue #674** (closed): Re-qualify temp-core startup grids under open_pdks f6eeac7
- **Issue #673** (closed): Re-qualify bias-core operating point and startup under open_pdks f6eeac7
- **PR #684**: test(sim): re-qualify native-device record under open_pdks f6eeac7
- **Issue #676** (closed): Re-qualify native-device characterization and PNP mismatch under open_pdks f6eeac7
- **Issue #376** (closed): Self-check: assert every spec/decision-records/DR-*.md is indexed in spec/README.md with its own status

### 2026-12-17

- **PR #671**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-16

- **PR #670**: chore(loom): resync installed Loom to v0.20.144
- **PR #669**: chore(loom): resync installed Loom to v0.20.136

### 2026-12-13

- **PR #668**: chore(loom): resync installed Loom to v0.20.125

### 2026-12-10

- **PR #589**: refactor(sim): share glitch/brown-out grading blocks via brownout_checker
- **Issue #586** (closed): Deduplicate shared grading logic between brownout_checker.py and glitch_checker.py

### 2026-12-09

- **PR #666**: sim(brownout-top): collect and grade the launched #153 jobs, launch the last 27 fleet jobs (ledger, stored grades)

### 2026-12-08

- **PR #664**: sim(brownout-top): collect the adopted #153 jobs, store grades in the artifact store, launch 62 remainder jobs
- **PR #663**: feat(brownout-top): launch ledger, cross-host restore/adopt and grade-as-collected for the tightened rerun
- **PR #662**: chore(loom): resync installed Loom to v0.20.112

### 2026-12-07

- **PR #661**: chore(loom): resync installed Loom to v0.20.108
- **PR #660**: sim(brownout-top): record the reltol2e-4-klu pilot stage and declare the 4 GiB waveform artifact cap
- **PR #658**: feat: split brown-out tightened rerun into declared fleet jobs
- **Issue #659** (closed): brownout split harness: unreachable NOT_COVERED fallback and a diverged submit_failures duplicate
- **Issue #651** (closed): sim: share the brown-out and glitch drivers' duplicated analyze_request walk through sim_common (57 identical lines, 4 lockstep edits in two days)
- **PR #652**: chore(loom): resync installed Loom to v0.20.101
- **PR #653**: refactor(sim): share the brown-out and glitch drivers' analyze_request walk through sim_common
- **PR #655**: refactor(sim): share the deck-list drivers' main() scaffold
- **PR #648**: feat(iq-top): measure por-iq in natural reset and record the ruled Iq definitions (DR-010)
- **Issue #654** (closed): sim: share the deck-list drivers' main() scaffold through sim_common (#641 residue: 85 identical lines in two drivers, 6 lockstep edits in 13 days)
- **Issue #499** (closed): Remove the installed klt and broker prerequisites from the deck-transport tripwire test

### 2026-12-06

- **PR #649**: test(sim): run the deck-transport tripwire test everywhere
- **PR #646**: fix(layout): regenerate the bjt_array streams at the sky130 difftap.10 pin (klt ae519b7923a1)
- **Issue #643** (closed): Regenerate bias_core's bjt_array with klt >= 9c7e7241 (sky130 difftap.10 base-well enclosure)

### 2026-12-05

- **PR #642**: refactor(sim): share the deck-request build loop across deck-transport drivers
- **Issue #641** (closed): Share the deck-request build loop across deck-transport drivers
- **PR #639**: chore(loom): resync installed Loom to v0.20.92

### 2026-12-04

- **PR #638**: Install Repo Skills 0.27.8

- **PR #636**: fix: attest item 9 with the cold-start PDK revision
- **PR #632**: refactor(iq-top): share one eligibility predicate for points and comparison rows
- **Issue #635** (closed): Record the active cold-start PDK revision in the item 9 attestation
- **Issue #629** (closed): Use one current eligibility rule in the Iq solver-sensitivity recorder
- **PR #631**: feat: predeclare and grade the E12c physical-start diagnostic
- **PR #630**: fix(iq-top): require every fresh onset waveform for agreement claim
- **PR #627**: chore(loom): resync installed Loom to v0.20.87
- **PR #626**: sim(iq-top): record the Gear and trapezoidal settled-current grids on the current DUT (E12c)
- **Issue #628** (closed): iq-top recorder reports first-sample agreement when a solver waveform is missing
- **PR #624**: chore(loom): resync installed Loom to v0.20.86
- **PR #622**: feat(iq-top): compare Gear and trapezoidal settled-current grids
- **PR #620**: docs(spec): record the DR-006 Iq two-key review — no limit released, reopen work in #618/#619
- **PR #613**: feat(sim): grade spec-row measurements in klt and cite the bias_core cold-start envelope for the two DR-003 rows
- **PR #611**: chore(loom): resync installed Loom to v0.20.84
- **Issue #609** (closed): Track the DR-006 two-key decision for the block Iq limits
- **PR #617**: sim(iq-top): add trtol20 solver follow-up joined to E12 controls
- **PR #603**: test(sim): share the klt fixture-selection check between the two stub-klt suites
- **Issue #608** (closed): Re-grade the remaining assembled iq-total branch exclusions using the E12 controls
- **Issue #602** (closed): Share the klt fixture-selection check across the corner-run and deck-transport tests

### 2026-12-03

- **PR #607**: feat(manifests): add the item-8 attestation inventory and its run record
- **Issue #459** (closed): T1 item 8: write the item-8 attestation inventory and run klt signoff --attest 8 on the characterization report
- **PR #601**: feat(sim): add temp_core pad-load bench with the DR-005 load record
- **PR #600**: feat: declare signoff spec rows and cite klt sim and yield envelopes
- **PR #596**: fix(sim): count class-B node phases in glitch NONPHYSICAL breakdown
- **Issue #598** (closed): Measure PTAT and CTAT pad loading for the proposed sensor-output row with klt sim
- **Issue #458** (closed): Declare the item 5 and item 6 spec-row sets in the manifest and cite klt sim / klt yield envelopes, with unratified rows marked as such
- **Issue #291** (closed): glitch-top: NONPHYSICAL breakdown line counts 0 node violations while rows tag them (pre-dip/post-dip not counted)
- **PR #585**: refactor(netlist): replace normalize() with klt netlist flags
- **Issue #504** (closed): Simplify design/netlist.py normalize(): use klt netlist --relative-paths/--no-provenance-header
- **PR #588**: fix(sim): render iq-top absent coverage from the stored record
- **Issue #587** (closed): iq-top: remove split ABSENT constant and dead MODEL_LIB alias in run_iq_campaign.py so render_md() emits rec["absent_coverage"]

### 2026-12-02

- **PR #584**: fix(sim): handle empty off-trend max in accuracy MC renderer
- **PR #582**: refactor(sim): render Monte Carlo summaries from the assembled record
- **PR #579**: refactor: retire LVS prefix exclusions and preserve subcircuit headers
- **Issue #583** (closed): Accuracy Monte Carlo writer leaves only JSON when every fleet request is refused
- **Issue #580** (closed): Remove nine redundant inputs from the accuracy Monte Carlo Markdown renderer
- **Issue #535** (closed): Retire unused lvs.drop_prefixes and leftover .subckt default stripping from compose-cell.py
- **PR #577**: refactor(sim): move the pnp-mismatch MC helpers from sim_common into the runner
- **Issue #574** (closed): Move single-caller pnp-mismatch MC helpers out of sim_common.py into run_pnp_mismatch.py

### 2026-11-30

- **PR #565**: docs: add ready-to-file upstream report for the sky130 nfet_05v0_nvt negative-pdits bins
- **PR #564**: docs: measure what the absent nrd/nrs adds to the pex deltas at ss/3.300V/27C
- **PR #563**: fix(sim): render early-assert records through sim_common and close the trailer-contract gap
- **PR #562**: docs: measure the #467 prediction on the extracted netlist at ss/3.300V/27C
- **PR #547**: chore: resync installed Loom surfaces
- **Issue #561** (closed): pex: extracted MOS instances carry no nrd/nrs while the schematic sets both on all 115 -- intended, and how much of each delta is it?
- **Issue #560** (closed): PDK: negative pdits in the sky130 nfet_05v0_nvt model (bin 11) fails ngspice's parameter check at ss and tt, so the check refuses both pex legs of temp_por_top before any 01v8 device
- **Issue #556** (closed): por-bias-ok-early-assert: route run_early_assert.py record rendering through sim_common and register it in the cross-runner contract suites

### 2026-11-29

- **PR #559**: docs: define records/ append-only as new paths only and name the CORRECTION-<issue>.md shape
- **PR #557**: docs: add ready-to-file upstream report for the sky130 01v8 ss negative-Pclm defect
- **PR #555**: docs: attribute the ss pex startup abort to a negative-Pclm nfet_01v8 model cell on X.xpor.XMN1
- **PR #552**: docs: add a correction note to the diagnosis-454-3 record
- **Issue #558** (closed): Document the correction-note convention for protected PEX records
- **Issue #553** (closed): PDK: negative Pclm in the sky130 nfet_01v8 ss corner (bin 41, W=0.42 um, L>=19 um) silently disables the model under ng_nomodcheck
- **Issue #550** (closed): diagnosis-454-3 README: correct two scope statements (tb .options, group-B row count)
- **PR #549**: docs: MOS model swap alone reproduces the ss/3.300V/27C pex abort
- **PR #524**: docs: attribute the block-level pex ramp no-crossing rows (solver branch, model swap, threshold)

### 2026-11-27

- **Issue #544** (closed): Remove the unconditional solver-dependence claim from the bias-core verdict
- **PR #545**: fix(sim): make the op-branch verdict defer to solver_dependence

### 2026-11-26

- **Issue #529** (closed): Enforce append-only CI checks for layout PEX records
- **PR #533**: fix: extend the append-only CI check to layout PEX records
- **Issue #539** (closed): Make the corner-run batch and deck-transport klt fixtures work with a noexec TMPDIR
- **PR #542**: test(sim): move the corner-run and deck-transport klt stubs into tracked fixtures
- **Issue #538** (closed): Stop generating a klt executable in the evidence-store self-test’s temporary directory
- **PR #540**: test(sim): move the evidence-store fake klt into a tracked fixture
- **PR #531**: fix(sim): keep klt's stderr for an unusable deck-list report
- **Issue #528** (closed): Consolidate the three deck-list report checks so malformed output preserves fleet diagnostics
- **PR #534**: fix: report klt stdout that is not a JSON object as NO-JSON
- **PR #525**: chore: ignore daemon-written .loom/account-ranking.codex state
- **Issue #530** (closed): submit_prepared and load_request_report crash on klt stdout that is JSON but not an object
- **Issue #523** (closed): gitignore: daemon-written .loom/account-ranking.* state makes check-main-clean.sh exit 3 spuriously
- **PR #527**: docs: record per-rail PEX ramp grid fleet run vs baseline
- **PR #526**: fix: measure PEX reset release at 80% of each final supply
- **PR #519**: docs: attribute the 51 block-level pex grid error rows with single-corner repros

### 2026-11-25

- **PR #518**: docs: record post-#501 block-level pex grid result in roadmap item 7

### 2026-11-24

- **PR #476**: docs: state klayout-tools#6025 as closed in bias-core and output-chain READMEs
- **Issue #470** (closed): Three cell READMEs still call klayout-tools#6025 open (outside #454's AC-6 scope)
- **PR #516**: docs: re-quote stale extract cards in two bias_core leaf READMEs
- **PR #512**: fix(layout): upper-case the bias_core family's net labels so the flat pex netlist loads
- **PR #511**: fix(sim): re-scope spiceinit provenance, group helper inlining, name sparse-grid cross product
- **PR #510**: fix(layout): re-render drc/extract evidence for 6 leaf cells onto the released sky130 deck
- **PR #509**: docs: quantify E8 VPOR-up mismatch tail vs the 2.97 V rail and disposition it as the recorded sigma's expected tail
- **PR #508**: fix(sim): sync early-assert manifest prose and probe grid lookup
- **PR #507**: docs(layout): drop unrecorded probe figure from bias_core pex README
- **Issue #515** (closed): corner-run.py:435 docstring says "both backends" then "the runner" — scope the ngspice_init clause to the fleet runner on the next edit of this file
- **Issue #514** (closed): layout: two leaf READMEs quote stale extract cards (bias_core_settle_flag M$10, bias_core_passives R$3)
- **Issue #506** (closed): sim: the pre-flight local probe figure cited in layout/bias_core/pex/README.md has no in-repo record
- **Issue #502** (closed): 9 cells now record LVS against the released deck while their DRC/extract evidence still cites the unreleased one
- **Issue #501** (closed): temp_por_top: make composed-sibling net labels case-consistent so klt pex output is simulatable
- **Issue #500** (closed): sim/por-bias-ok-early-assert: sync stale pre-XMOKA manifest prose and minor runner hygiene
- **Issue #497** (closed): corner-run.py no longer stages sim/spiceinit: stale provenance docs and a dead constant
- **Issue #494** (closed): por-comparator-thresholds: VPOR-up exceeds the DR-001 2.97 V low rail on 4 of 120 paired and 5 of 300 fresh mismatch draws
- **PR #505**: feat(sim): measure POR thresholds against extracted bias_core parasitics
- **Issue #487** (closed): sim: measure VPOR up/down/hysteresis with the extracted bias_core against the re-rendered layout
- **Issue #490** (closed): docs: four stale "153/153" LVS device counts after the #473 re-render landed 154/154
- **Issue #473** (closed): layout: re-implement bias_core_settle_flag (and re-assembly bias_core / temp_por_top) after the #455 OK-detector schematic changes
- **PR #488**: layout: re-render OK-detector leaf and assemblies for the landed #455 schematic
- **PR #498**: sim: deterministic forced-offset reproduction of early BIAS_OK / POR_RAW pulse
- **PR #496**: docs(layout): make generated .ref.spice banner describe build_reference accurately
- **Issue #495** (closed): bias_core OK detector: early BIAS_OK assertion glitches POR_RAW at VDD~1.82 V on cold mismatch draws (uncorrected, now masked by the uic startup)
- **PR #491**: sim: start mismatch-MC transient from the all-zero state; 120/120 and 300/300 valid
- **PR #485**: feat: run corner-run grids through klt sim on the fleet, local only for single points
- **Issue #484** (closed): compose-cell.py's generated-reference provenance banner understates the transformations (and now names a removed one)
- **PR #477**: feat: add block-level klt pex evidence for temp_por_top (cannot-grade, net-label case collision)
- **Issue #474** (closed): Resolve cold-mismatch BIAS_OK chatter and initial-timepoint transient aborts after #455
- **Issue #327** (closed): corner-run.py: run full grids on the fleet and support all four rejected manifests

### 2026-11-23

- **Issue #493** (closed): Attestation item-9 pins 13 hot sim runner sources, so concurrent sim PRs collide in a conflict only a local_only re-attest can resolve
- **PR #492**: test(sim): exercise render_mc_md in the MC 'Not sampled' bullet test
- **Issue #489** (closed): test_mc_statistics: render_mc_md 'Not sampled' bullet has no real test (tautological assertion)
- **PR #486**: fix(sim): derive MC record prose from effective grid overrides
- **PR #483**: refactor(layout): retire unused lvs.params, lvs.drop_kwargs and block from_stage
- **PR #482**: fix: store falsy supersedes in new sim records instead of the (none) sentinel
- **Issue #481** (closed): por-comparator-thresholds: --axis mc record renders manifest prose for the un-overridden grid when --mc-process/--mc-seed are used
- **PR #475**: design+sim: fix bias_core OK-detector mismatch margin and chatter; 0 non-releasing mismatch samples (issue #455)
- **Issue #455** (closed): bias_core OK-detector: BIAS_OK never asserts in 38 of 120 mismatch samples, so reset never releases; find the device and fix the design
- **Issue #353** (closed): Collapse the four `supersedes` encodings into one: the display placeholder `(none)` is load-bearing machine state in two runners
- **Issue #321** (closed): Remove undeclared descriptor keys from compose-cell.py (lvs.params, lvs.drop_kwargs, blocks[].from_stage): no committed cell recipe uses them

### 2026-11-21

- **PR #466**: refactor(sim): drop run_solver_sweep's interp() duplicate of sim_common.interp_at
- **PR #465**: fix: reset the supply-ramp cross-check for each variant
- **Issue #463** (closed): Replace run_solver_sweep.interp with sim_common.interp_at (#170 residue)
- **Issue #457** (closed): Scope the supply-ramp cross-check to its variant so the next record cannot inherit it
- **PR #469**: docs: record passing klt pex re-run at the 0.9.2 pin; correct closed klayout-tools#6025 status

### 2026-11-20

- **PR #464**: fix(layout): recompose temp_por_top onto the massist leaf stream, retire the XMASSIST LVS exclusion
- **Issue #453** (closed): Re-compose temp_por_top from the current por_output_chain stream: retire the XMASSIST LVS exclusion and re-run DRC/LVS/ERC at klt 0.9.2

### 2026-11-19

- **PR #448**: fix: compute pnp-mismatch signal ratio once so a zero mean records a failed check
- **Issue #446** (closed): Compute the PNP mismatch signal ratio once so a zero mean records a failed check

### 2026-11-18

- **PR #444**: docs(roadmap): move declined #308 item to Not planned and reconcile decided issues
- **PR #442**: docs: state the real blocker on the attest-layout replacement roadmap item
- **PR #440**: docs: fix stale claims that target-spec.md does not exist
- **PR #439**: refactor: drop inert capacity_wait_s parameter from submit_batch
- **PR #436**: ci: bump signoff klt pin to 0.9.2 and re-render manifests
- **PR #435**: spec: relocate ratified target-spec rows to spec/target-spec.md and pin them in item 10
- **PR #434**: refactor(sim): drop caller-side fleet concurrency-cap retry in favor of klt capacity_wait_s
- **Issue #443** (closed): docs/ROADMAP.md: the declined #308 item sits under ## Next, and line 119 still calls it undecided
- **Issue #441** (closed): docs/ROADMAP.md:75 names a satisfied klt-pin prerequisite for the attest-layout.py replacement (#308)
- **Issue #438** (closed): Six live docs still assert spec/target-spec.md does not exist (false after PR #435)
- **Issue #437** (closed): corner-run.py: submit_batch's capacity_wait_s parameter is inert after #314
- **Issue #433** (closed): Bump signoff-manifest CI pin klayout-tools 0.8.0 -> 0.9.x and re-render manifests
- **Issue #342** (closed): Guide's automated docs tick reds the signoff gate whenever it edits README.md (hashed in item-10's hygiene envelope)
- **Issue #314** (closed): Remove the caller-side fleet concurrency-cap retry (cap_retry): klt has waited this refusal out itself since 0.8.0
- **Issue #308** (closed): Replace layout/bin/attest-layout.py with klt signoff --attest 2 (native since klt 0.9.0; needs the CI pin bumped from 0.8.0)
- **PR #431**: ci: add the merge_group trigger and teach the append-only gate merge-group baselines
- **Issue #429** (closed): Merge queue: add the merge_group trigger and adapt the PR-metadata gates

### 2026-11-17

- **PR #427**: docs: cite real-bias-core corner envelope (22 mV, 16 mV tt/ss) in mismatch-MC comparisons
- **Issue #386** (closed): characterization-report/README: the '18 mV corner envelope' compared against the mismatch sigmas is the ideal-bias span, not real-bias-core's
- **PR #423**: chore(loom): resync installed Loom to v0.19.1306
- **PR #422**: feat(sim): keep the enable/clamp-path MC diagnostics; POR non-release mechanism established — bias_core BIAS_OK never asserts
- **Issue #401** (closed): por_comparator: 38 of 120 local-mismatch realisations never release POR_RAW, and the count is not the upper tail of the releasing distribution
- **PR #421**: docs: time-scope stale klt hvi-marker capability statements to their render pins
- **PR #419**: feat(layout): draw the native-Vt XMASSIST in por_output_chain; LVS match 34/34 with no exclusion
- **Issue #420** (closed): Stale tool-capability and blocker statements in layout/ and docs/ after klt grew the native-Vt (hvi+lvtn) flavour
- **Issue #97** (closed): Lay out por_output_chain as the next DRC/LVS-verified POR leaf

### 2026-11-16

- **PR #416**: test(sim): cover the tripwire's two live-fire paths -- a tripped marker and an accepted argv
- **PR #414**: fix: cmd_compare's append-only guard covers both record twins, pathfully, before grading
- **PR #413**: test(sim): put per-runner CLI probes behind a tripwire klt that refuses klt sim
- **PR #412**: docs: state the closed-corners/ exemption in the manifest byte-rule paragraph
- **PR #411**: ci: bound graded T1 count and check manifest pins against envelopes
- **PR #410**: test: retire pnp-mismatch's stale FIXTURE_SEEDS entry (Fixes #408)
- **PR #407**: test: make raise_statement fail loudly on long or unterminated raises
- **PR #385**: refactor(sim): route iq-top's classify_failure through sim_common.classify_error (one vocabulary for the klt timeout)
- **PR #378**: refactor(sim): route thresholds trace decimation through sim_common.decimate
- **Issue #415** (closed): test(sim): ship the two now-possible regression tests for the deck-transport tripwire
- **Issue #408** (closed): self-checks red on main since #395: run_pnp_mismatch.py regained real corpus coverage, so its FIXTURE_SEEDS entry is stale
- **Issue #403** (closed): sim/README.md: state the closed-corners/ exemption in the artifact-manifest byte-rule paragraph
- **Issue #402** (closed): run_accuracy_mc.py's record guard is a third wording #369's greps missed, and it only checks the .md
- **Issue #398** (closed): raise_statement() in test_pdk_pin.py silently truncates long raises and rejects bind-then-raise
- **Issue #389** (closed): CI cannot see a T1 signoff regression: nothing bounds t1_met_count or checks the manifest pin against the envelope's provenance.input.content_hash
- **Issue #371** (closed): iq-top: route the sixth classify_error copy through sim_common (10db1d54 residue; renamed classify_failure, two vocabularies for one klt timeout)
- **Issue #363** (closed): Tighten the capacity-wait CLI probe guard: cli() checks token presence, not that argparse rejects it
- **Issue #341** (closed): Route the fifth campaign's trace writer through sim_common.decimate, and delete the dead read_trace (1e17ab35 residue)
- **PR #406**: fix: repo-root-relative DR annotation paths; scope malformed-row check to DR rows
- **PR #400**: refactor: drop dead local assignments flagged by ruff F841
- **PR #395**: evidence: live pnp-mismatch record from store-routed runner (#325 acceptance step 6)
- **PR #390**: refactor(sim): route the last two hand-rolled append-only guards through refuse_existing
- **Issue #397** (closed): CI gate conflict: artifact-manifest byte rule vs closed append-only corners/ blocks store-routed re-runs
- **Issue #394** (closed): check_decision_record_index.py: wrong ::error annotation path, and malformed-row check applies to the whole README
- **Issue #391** (closed): Remove the four unused locals ruff F841 flags (the half of #361's residue it left behind)
- **Issue #369** (closed): Convert the last two hand-rolled append-only guards in sim/bin/ to sim_common.refuse_existing
- **Issue #335** (closed): Live verification: one real record from a store-routed runner (issue #325 acceptance step 6)
- **PR #379**: sim: mismatch Monte Carlo record and mode for the por_comparator thresholds (issue #348)
- **PR #352**: docs(layout): drop _klt_common.py's stale caller count and provenance claim
- **PR #392**: test: guard the one-definition pin-refusal invariant as source contract
- **PR #396**: test(sim): pin non-re-renderable records in an explicit, doubly-guarded registry
- **PR #357**: refactor(sim): dispatch write_wave_fixture on the .gz suffix and adopt it in the last two checkers
- **PR #381**: refactor(sim): render the fleet-PDK record sentence from one shared renderer
- **Issue #348** (closed): por-comparator-thresholds: mismatch Monte Carlo on VPOR up, VPOR down and hysteresis
- **Issue #344** (closed): Delete the false provenance narrative in _klt_common.py's docstring: three importers, not "one caller today", and README calls the same file a byte-for-byte port
- **Issue #388** (closed): No source-level guard test for the single-definition invariant #338 just established (pdk_mismatch_message)
- **Issue #367** (closed): Nine committed sim records cannot be re-rendered from their own .json twin (renderers resolve post-dating schema keys by hard key)
- **Issue #351** (closed): Route the last two checkers' wave-fixture writers through sim_common.write_wave_fixture (ea999aa7 residue; 345 KiB uncompressed in-tree)
- **Issue #368** (closed): Dedupe the fleet-PDK record sentence: one sim_common renderer, not six hand-assembled bridges

### 2026-11-15

- **PR #374**: feat(sim): first cell-level PVT record for por_output_chain, plus batch-submit capacity wait
- **PR #359**: refactor(sim): declare the fleet capacity-wait flag once, defaulting to the host rule
- **PR #393**: ci: guard the decision-record index in spec/README.md with a self-checking checker
- **PR #382**: chore(sim): remove the four unused imports ruff F401 flags
- **PR #387**: docs(roadmap): re-anchor the Now list to main @ 98a0d49c and state the re-anchor trigger
- **PR #355**: refactor(sim): route the last two PDK pin refusals through cr.pdk_mismatch_message
- **PR #377**: refactor(sim): rename iq-top's stride thinner decimate to thin_uniform
- **PR #372**: refactor(sim): route the thresholds per-point .log and error_class through sim_common
- **PR #354**: refactor(sim): build the deck-list record's batch provenance in sim_common, not twice
- **PR #373**: refactor(sim): drop dead boolean scaffolding from brownout/glitch checker stand-ins
- **PR #383**: refactor(census): make the sibling memo actually cache, drop dead run_census(cell_dir=) and the double cell.json parse
- **Issue #349** (closed): Add a cell-level testbench and PVT record for por_output_chain
- **Issue #339** (closed): Consolidate the fleet capacity-wait flag: one field, eleven CLI declarations, two names, nine defaulting it off
- **Issue #361** (closed): Remove the four unused imports ruff F401 flags: one 25e5f542 residue plus three never used in their file
- **Issue #362** (closed): docs/ROADMAP.md: re-anchor the Now list against current main and state what triggers a re-anchor
- **Issue #338** (closed): Route the last two PDK pin-mismatch messages through cr.pdk_mismatch_message (#292 residue, already drifted to pdk.variant)
- **Issue #356** (closed): iq-top: rename run_iq_campaign.decimate — the bare name is sim_common's change-triggered decimator everywhere else in sim/
- **Issue #365** (closed): por-comparator-thresholds: route the last inline point_log and error_class copies through sim_common (10db1d54 residue; the error_class copy cannot say `timeout`)
- **Issue #350** (closed): Consolidate the record's deck-list batch provenance block into sim_common (#297 residue: 45 identical lines in both bespoke runners)
- **Issue #334** (closed): Remove dead boolean scaffolding in the brownout/glitch synth stand-ins (`and False` guard, no-op `pass` branch, subsumed disjunct)
- **Issue #364** (closed): pad-island-census.py: three inert leftovers — a memo cache that never caches, an unused run_census(cell_dir=), and a double cell.json parse
- **PR #375**: docs(spec): index all seven decision records in spec/README with per-DR status table
- **Issue #346** (closed): Index DR-004, DR-005 and DR-007 in spec/README.md
- **PR #366**: refactor(sim): render every record's append-only trailer from one sim_common helper
- **Issue #337** (closed): Consolidate the duplicated record-markdown trailer into sim_common (10 renderers, 4 drifted footer texts)
- **PR #370**: docs(report): index the mirror-degeneration record and retire #86 as an open owner
- **Issue #347** (closed): Characterization report: cite the mirror-degeneration record and correct the #86 wording

### 2026-11-14

- **PR #345**: docs: roadmap as of 2026-11-13
- **PR #343**: feat(sim): derive a three-state fleet-PDK-vs-pin verdict in every runner's record
- **Issue #333** (closed): Compare the recorded fleet-runner PDK stamp with the sim/pdk.json pin (today it is recorded, never checked)
- **PR #336**: refactor(sim): route the last six runners through evidence_store and close corners/ to additions
- **Issue #325** (closed): Route the six remaining sim runners through evidence_store: they still commit raw corner bytes in-tree (1 MB added since adoption)
- **Issue #360** (closed): por-comparator-thresholds: adopt sim_common.decimate + write_gz_rows in run_thresholds_campaign.write_trace (the fifth, un-migrated trace writer)
- **Issue #358** (closed): run_glitch_campaign.py rides one flag for two retry mechanisms: the capacity wait is also the concurrency-cap poll
- **PR #332**: refactor(sim): read the fleet's PDK through one sim_common helper, not five
- **Issue #328** (closed): Share one fleet-PDK reader in sim_common: 3 private copies, and 3 runners record the client's PDK as fleet_pdk_report

### 2026-11-13

- **PR #330**: refactor(sim): submit the last two local ngspice grids through klt sim as deck-list requests
- **Issue #319** (closed): Remove the local ngspice grid launchers from run_op_branch.py and run_pnp_mismatch.py: submit through klt sim like the other runners
- **PR #320**: refactor(sim): share the campaign submit bootstrap across the nine fleet runners
- **Issue #307** (closed): Share the campaign cmd_run bootstrap in sim_common (9 copies; 3 runners submit from a dirty tree, 1 bypasses submit_prepared)
- **PR #326**: refactor(sim): one shared per-request report triage for the six campaign graders
- **Issue #322** (closed): Share the per-request report triage in sim_common (6 hand copies; 2 drop client_klt_version, 3 wordings for one failure)
- **PR #324**: fix(sim): grade the accuracy-MC `none` control against the expected corner grid
- **Issue #318** (closed): accuracy-MC `none` control: a process section with no report is absent from the corner count and cannot make the control NOT VERIFIED
- **PR #315**: fix(sim): derive accuracy-MC record PDK and fleet engine from the run
- **Issue #312** (closed): run_accuracy_mc.py writes a hardcoded open_pdks commit and a '?' ngspice fallback into its record header
- **PR #317**: fix(sim): grade the accuracy-MC `none` control three-state so an empty one cannot PASS
- **Issue #310** (closed): temp-core-accuracy-mc: negative control can PASS with zero compared samples; drop hardcoded none_max_sd_V and dead local
- **PR #316**: fix(sim): make load_corner_run() return the one registered corner_run module
- **Issue #304** (closed): Make load_corner_run() reuse the loaded module: drop three guards that still let corner-run.py load twice
- **PR #313**: fix(sim): derive the solver sweep's record PDK/Tools lines from the run
- **Issue #306** (closed): run_solver_sweep.py writes a hardcoded 'fleet runner klt 0.5.0' into record Tools lines
- **PR #311**: fix(manifests): walk list-valued evidence entries and object `file` refs in check-citations.py
- **Issue #302** (closed): check-citations.py silently skips list-valued manifest evidence entries (item 11)
- **PR #300**: refactor(sim): derive each record's fleet/host tool versions instead of hardcoding them
- **Issue #297** (closed): Share the record pdk/tools provenance block across fleet runners (7 copies; 4 hardcode stale tool versions)
- **PR #305**: feat(manifests): gate items 1 and 9 with klt's own local_only attest check
- **PR #301**: feat(manifests): re-hash attestation.checks[] files so source edits fail CI
- **Issue #299** (closed): signoff gate never re-hashes item 1 and item 9 attested files, so source edits silently stale the envelopes
- **PR #298**: fix(netlist): strip klt's klt-netlist-inputs provenance line in normalize()
- **Issue #295** (closed): design/netlist.py --check fails on main: committed netlists predate klt's klt-netlist-inputs provenance line
- **PR #296**: refactor(sim): hoist the attemptN reader, point_log and classify_error into sim_common
- **Issue #293** (closed): Consolidate six drifted attemptN readers (and point_log/classify_error) into sim_common
- **PR #294**: refactor(netlist): resolve the PDK through corner-run.py instead of a private copy
- **Issue #292** (closed): Dedupe PDK pin resolution: design/netlist.py re-implements corner-run.py's resolver (already drifted)
- **PR #290**: sim(glitch-top): fleet re-run of vdd_slew_v1.2_h0.0002_s200000 with lowered request timeout
- **Issue #181** (closed): glitch-top: re-run failed vdd_level request vdd_slew_v1.2_h0.0002_s200000 (45 ERROR points)

### 2026-11-11

- **PR #288**: chore: remove retired guard reproducer now covered upstream
- **Issue #191** (closed): Remove docs/guard-repro reproducer: stale, unreferenced test of a Loom-managed hook

### 2026-11-07

- **PR #286**: sim: measure DR-007 mirror-degen mirror-term ratio on the batch fleet
- **Issue #284** (closed): sim: measure DR-007's degenerated-mirror projection with a mirror-term MC variant run

### 2026-11-06

- **Issue #229** (closed): Live fleet verification of campaign-driver evidence storage (follow-on from PR #226)
- **PR #281**: test: run brownout campaign tests in self-checks CI, stub PDK lookup
- **Issue #280** (closed): Wire sim/brownout-top/selftest/test_brownout.py into self-checks CI; fix its 4 PDK-bound tests
- **PR #278**: chore(manifests): re-attest item 9 after runner drift
- **Issue #276** (closed): Re-attest item 9 after sim_common cap_retry refactor (#275)
- **PR #275**: refactor(sim): share fleet concurrency-cap retry in sim_common
- **Issue #274** (closed): Consolidate three copies of fleet concurrency-cap retry into sim_common

### 2026-11-05

- **PR #273**: ci: run corner-run batch and sim_common waveform tests in self-checks
- **Issue #272** (closed): Wire unrun sim/bin tests into self-checks CI (one already failing)

### 2026-11-02

- **Issue #260** (closed): T1 item 11 (power delivery): block-level temp_por_top ERC spec that accounts for the NT-biased temp_core nwells (2 erc.missing_tie)
