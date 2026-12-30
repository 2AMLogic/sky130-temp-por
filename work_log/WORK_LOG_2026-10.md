# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-28

- **PR #265**: fix: name both graded tie classes in temp_por_top ERC ties_disclosure
- **Issue #263** (closed): temp_por_top ERC spec: ties_disclosure still says only nwell->VDD is graded
- **PR #262**: feat: add block-specific ERC supply spec for temp_por_top NT wells
- **PR #261**: fix: grade signoff items 3, 4, 11 against temp_por_top, not bias_core
- **Issue #259** (closed): T1 status: correct README and signoff-report claim that items 3, 4 and 11 are met — they grade the bias_core sub-block; block-level temp_por_top LVS is partial and ERC has 2 findings
- **PR #258**: refactor: hoist selftest record scaffolding and wave fixture writer into sim_common
- **Issue #254** (closed): Consolidate duplicated selftest record scaffolding and fixture writer into sim_common
### 2026-10-27

- **PR #256**: fix: make package.json check scripts run self-checks.yml steps instead of exiting 0
- **Issue #255** (closed): Hermit: package.json check scripts always exit 0; run the real self-checks or fail loudly
- **PR #253**: chore(klt): bump klayout-tools pin to 0.8.0 and re-render signoff evidence
- **Issue #252** (closed): Bump klayout-tools pin 758c6e224053 → 0.8.0
- **PR #251**: refactor: hoist probe, append-only guard and spiceinit loader into sim_common
- **Issue #247** (closed): Consolidate duplicated probe, append-only guard, and spiceinit loader into sim_common
- **Issue #203** (closed): Consolidate duplicated .end-stripping idiom into sim_common (10 copies)
- **PR #248**: fix: regenerate layout streams under the pinned klt and re-sync bias_core ports
- **Issue #243** (closed): Re-generate leaf layout streams under the pinned klt: committed leaf GDS now show 351 poly.endcap.diff.1 DRC violations
- **PR #246**: refactor: build campaign fleet requests through sim_common.base_request
- **Issue #245** (closed): Consolidate duplicated fleet-request scaffolding (batch block, MODEL_LIB) in campaign build_request into sim_common
- **PR #244**: feat: assemble temp_por_top GDS from the leaf streams and cite it for T1 item 2
- **Issue #240** (closed): T1 item 2 (layout): assemble the temp_por_top GDS from the committed leaf cells and cite it as block-level layout evidence
### 2026-10-23

- **PR #236**: refactor: netlist sim testbenches via klt netlist, remove raw xschem path
- **Issue #235** (closed): Remove raw-xschem netlist_with_xschem from sim harness: use netlist_with_klt everywhere
- **PR #237**: refactor(sim): share record-assembly helpers between brownout and glitch drivers
- **Issue #228** (closed): Consolidate duplicated record-assembly block in brownout/glitch campaign drivers into sim_common

- **PR #231**: sim(glitch-top): fleet subset run record with stored-evidence manifest
- **PR #233**: fix(sim): glitch record skips evidence store for empty classes
- **Issue #230** (closed): glitch-top record fails on a single-class subset run: empty stage refused for the all-NOT_COVERED class
- **PR #227**: refactor: hoist DUT .end-strip and ng_nomodcheck control into sim_common
- **Issue #225** (closed): Dedupe campaign-runner netlist boilerplate (.end strip, ng_nomodcheck banner) into sim_common
- **PR #226**: feat(sim): store campaign driver evidence in the artifact store
- **Issue #218** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **PR #224**: feat(signoff): attest design sources and cite the item-1 envelope
- **Issue #220** (closed): T1 item 1: run the design-source attestation through klt netlist (#193) and commit the passing envelope
- **PR #222**: feat(sim): add --backend batch to corner-run for fleet-routed PVT grids
- **Issue #219** (closed): corner-run.py: add a klt sim --backend batch path so the six local-grid experiments can be re-run on the fleet
- **PR #221**: feat(sim): route new corner-run evidence through the fleet artifact store

### 2026-10-20

- **PR #212**: refactor(design): netlist via klt netlist instead of raw xschem
- **Issue #193** (closed): Replace raw xschem call in design/netlist.py with klt netlist (drop hand-rolled PDK lookup, no timeout)
- **PR #215**: fix: refresh item-10 attestation envelope for edited self-checks.yml
- **Issue #214** (closed): signoff-manifest red on main: item-10 attestation envelope drifted after #192
- **PR #192**: fix(pdk): re-pin open_pdks to f6eeac7 via ciel and refuse a mismatched tree
- **Issue #188** (closed): Re-pin the sky130 PDK to open_pdks f6eeac7 (ciel 2.6.1) so testbenches name an installable revision (T1 item 9)
- **PR #207**: refactor(sim): share trace decimation and gz writer across checkers
- **Issue #206** (closed): Consolidate duplicated trace writer and decimation loop in sim checkers (6 copies)

### 2026-10-17

- **PR #200**: refactor(sim): consolidate corner_id, fmt and batch-submit core into sim_common
- **PR #198**: feat(signoff): attest T1 items 1, 9 and 10 via klt inventories
- **Issue #199** (closed): Consolidate corner_id/fmt and batch-submit copies into sim_common
- **Issue #186** (closed): T1 items 1, 9 and 10: commit design-source, testbench and repo-hygiene inventories and attest them with klt signoff --attest
- **PR #196**: refactor(sim): share klt_version and testbench netlist head via sim_common
- **PR #194**: docs: confirm temp_core mismatch figure and propose DR-007 accuracy design change
- **PR #190**: chore(signoff): bump klt pin to 758c6e224053 and re-render report
- **Issue #195** (closed): Dedupe sim campaign helpers: klt_version and tb_netlist_head copied across runners
- **Issue #187** (closed): temp_core accuracy: the 3-sigma mismatch error is about 25x the draft untrimmed target; confirm the figure, then propose a fix before the accuracy row can be ratified
- **Issue #185** (closed): Bump the pinned klt build to one that grades T1 items 1, 2, 9 and 10 on artifact-anchored evidence, and re-render the signoff report

### 2026-10-15

- **PR #180**: refactor(layout): retire unused lvs.dependency_variants from compose-cell
- **PR #179**: test: add guard reproducer and controls for /tmp-cwd relative writes
- **Issue #110** (closed): Remove unused LVS dependency-variant support from compose-cell.py
- **Issue #106** (closed): Brown-out and glitch-immunity matrix for assembled temp_por_top (porting-plan §3.4/§3.5)
- **Issue #88** (closed): Guard false positive: worktree write confinement rejects resolved /tmp loop paths

### 2026-10-12

- **PR #176**: sim: glitch-top POR_RAW-domain and VDD-level glitch campaign (#117)
- **Issue #117** (closed): Characterize POR_RAW-domain and VDD-level glitch immunity as distinct assembly experiments

### 2026-10-11

- **PR #172**: sim: consolidate duplicated waveform primitives into sim_common (#170)
- **PR #171**: sim: brownout-top declares reltol2e-4-klu variant and the enforced 3600 s job limit (#153)
- **PR #169**: sim: brownout-top tightened-solver (reltol2e-4) re-run harness + pilot record (#153)
- **Issue #170** (closed): Consolidate duplicated waveform primitives across ramp and brown-out checkers
- **PR #167**: sim: temp-core accuracy Monte Carlo campaign with per-term error budget (#105)
- **PR #166**: ci: preserve frozen netlist snapshots and corner evidence as append-only (#165)
- **PR #163**: ci: enforce append-only simulation records against the Git baseline
- **PR #161**: Solver-sensitivity replicate for natural-release iq-total (45 points x 3 variants)
- **PR #158**: ci: gate brown-out checker synthetic verdict cases
- **Issue #105** (closed): Full-signal-path mismatch Monte Carlo for temp_core accuracy (DR-003 TBD-1, T1 item 6)
- **Issue #165** (closed): Preserve frozen simulation decks and raw corner evidence in CI
- **Issue #164** (closed): Auditor Capability Request: Python interpreter for local evidence checks
- **Issue #162** (closed): CI: enforce append-only simulation records against the Git baseline
- **Issue #160** (closed): Resolve assembled iq-total exclusions with a full-grid solver-sensitivity replicate
- **Issue #159** (closed): Guard decision: retain confirmation for detached-checkout hard resets
- **Issue #156** (closed): CI: gate the brown-out checker synthetic verdict cases
- **Issue #155** (closed): Guard decision: retain confirmation for main-checkout stash

### 2026-10-10

- **PR #154**: sim: as-drawn brown-out campaign over independent dip axes x PVT (#116)
- **PR #152**: sim: EN-high base control lands; six temp_core cold-start FAILs not reproduced on any variant
- **Issue #116** (closed): As-drawn brown-out campaign: independent depth, duration and falling-slew matrix
- **Issue #86** (closed): temp_core startup records fail at six points inside the ratified envelope; demonstrate or record the cause

- **PR #150**: sim: diagnose the two RESETn re-assertions in the as-drawn ramp campaign (#142)
- **PR #149**: sim: solver/ramp discrimination sweep of temp_core cold-start FAILs (partial; fleet capacity)
- **Issue #142** (closed): supply-ramp-top: RESETn re-asserts after release at 2 of 360 as-drawn PVT/ramp points
- **PR #147**: refactor(sim): consolidate klt_version/load_manifest/load_wave into sim_common
- **Issue #140** (closed): Consolidate duplicated klt_version/load_manifest/load_wave helpers into sim_common.py (load_wave has drifted)
- **PR #145**: pad-island-census: cross-net merge check, gated sibling fallback, 3-state frame (#92)
- **PR #144**: bias_core: declare nwell->VDD tie, disclose p_substrate; T1 item 11 met (#90)
- **PR #143**: sim(supply-ramp-top): as-drawn 360-point fleet campaign after XMN1 fix (#101)
- **PR #141**: Post-layout (klt extract/pex) re-run of the por_comparator threshold campaign (T1 item 7)
- **Issue #92** (closed): pad-island-census: fail on cross-net island merges and gate the unpromoted-sibling-port fallback
- **Issue #90** (closed): bias_core ERC: declare (or disclose) well/substrate ties so T1 item 11 grades past supply_spec_incomplete
- **Issue #101** (closed): por_output_chain: XMN1 (L=25) has no valid model bin in the pinned PDK, so as-drawn temp_por_top cannot be simulated
- **Issue #124** (closed): Post-layout (klt pex) re-run of the por_comparator threshold campaign (T1 item 7)
- **Issue #132** (closed): Guard decision: retain main-checkout write confinement for sweep checkpoint writes

### 2026-10-09

- **PR #139**: docs(spec): DR-006 proposed Iq rows recommendation (TBD-4/5/6)
- **Issue #136** (closed): Draft DR recommending sky130 Iq rows (TBD-4/5/6) from committed iq-top evidence
- **PR #135**: Reject non-finite and malformed waveforms before Iq grading
- **PR #131**: docs(spec): align spec/README.md with DR-003 ratification (#127)
- **PR #134**: docs(spec): DR-005 proposed temp_buffer scope and PTAT/CTAT load assumption (#125)
- **PR #130**: docs(spec): DR-004 proposed sky130 POR threshold/hysteresis/ramp recommendation
- **PR #128**: Refresh characterization report and add coverage guard (#122)
- **PR #126**: docs(readme): align ratification-status statements with DR-003
- **Issue #133** (closed): Reject non-finite and malformed waveforms before Iq grading
- **Issue #127** (closed): spec/README.md: decision-records bullet says DR-003 is still proposed (ratified scoped to rows 1 and 6)
- **Issue #125** (closed): Decide temp_buffer scope and the Sensor-output row via a decision record
- **Issue #123** (closed): Draft DR recommending sky130 VPOR↑/VPOR↓, hysteresis and supply-ramp rows from committed #98/#102 evidence (T1 item 5)
- **Issue #122** (closed): Refresh the stale characterization report and add coverage guard so it cannot silently rot (T1 item 8)
- **Issue #85** (closed): README: ratification-status paragraphs outside the target table are stale after DR-003 rows 1 and 6 were ratified
- **PR #121**: sim(iq-top): assembled temp_por_top Iq campaign, por-iq / iq-total / temp-iq (#107)
- **Issue #107** (closed): Block-assembly Iq characterization: por-iq, temp-iq, iq-total (DR-003 TBD-4/5/6)
- **PR #119**: sim: record fleet refusal of as-drawn supply-ramp re-run (#101)
- **PR #115**: refactor(sim): hoist duplicated campaign-runner helpers into sim_common (#114)
- **PR #113**: sim: por_comparator VPOR-up/VPOR-down/hysteresis over PVT (por-comparator-thresholds campaign)
- **Issue #114** (closed): Consolidate duplicated helpers across the two batch campaign runners into sim_common.py
- **Issue #102** (closed): Characterize por_comparator VPOR↑/VPOR↓ and hysteresis over PVT (resolves DR-003 TBD-2/TBD-3 evidence gap)
- **Issue #96** (closed): Guard decision: retain confirmation for untracked layout cleanup
- **PR #111**: fix: por_output_chain XMN1 to a legal nfet_g5v0d10v5 model bin (L=20 W=0.42) (#101)
- **PR #109**: layout: add temp_core leaf cell (DRC clean, LVS match 48/48, no exclusions)
- **PR #108**: ci: run repo self-checks on every push (#103)
- **PR #100**: sim: assembled temp_por_top supply-ramp campaign across rates and PVT
- **PR #99**: layout: por_output_chain leaf (DRC clean, LVS match minus native XMASSIST) (#97)
- **PR #95**: layout: por_comparator leaf cell (21 devices), DRC clean, LVS match (#82)
- **Issue #104** (closed): Lay out temp_core as a DRC/LVS-verified leaf (T1 item 2)
- **Issue #103** (closed): CI: run the repo's existing self-checks (netlist export, checker selftests) on every push
- **Issue #98** (closed): Record assembled temp_por_top supply-ramp behavior across rates and PVT
- **Issue #82** (closed): T1 item 2: lay out por_comparator (21 devices) with the compose-cell recipe, DRC clean and LVS matched
### 2026-10-08

- **Issue #34** (closed): T1 item 2/10 continued: remaining bias_core device groups + full-cell assembly
- **PR #91**: bias_core: wire all cross-block nets on met3-met5, LVS match 50/50 devices, 27/27 nets (#81)
- **PR #87**: docs: block-level characterization report (T1 item 8)
- **PR #83**: spec: ratify DR-003 via the two-key ceremony (operating temperature + supply rows only)
- **Issue #81** (closed): bias_core: wire the nine remaining cross-block nets on the met3–met5 planes klayout-tools#2738 added (T1 items 4 and 11)
- **Issue #64** (closed): bias_core: wire remaining cross-block nets (pg/pb/n2/na/nbtop/VREF/nokx) once layer-assignment tooling improves
- **Issue #40** (closed): bias_core: full-cell assembly (compose all device-group sub-blocks)
- **Issue #31** (closed): T1 item 8/10: aggregate a block-level characterization report
- **Issue #78** (closed): Run the two-key ratification ceremony on DR-003 (target-spec table)

