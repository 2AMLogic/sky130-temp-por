# Record 20261220-051959-7c13b5bc-vdd_level-current-design-698

- **Record ID**: 20261220-051959-7c13b5bc-vdd_level-current-design-698
- **Experiment**: `glitch-top` — Assembled temp_por_top glitch immunity as two separately reported classes: POR_RAW-domain pulse injection (instrumented) and VDD-level supply glitches (unmodified), over the PVT grid
- **Glitch class (this record covers ONLY this class)**: `vdd_level` -- VDD-level supply glitch (unmodified assembly). characterise the boundary between 'the dwell visibly rejects' and 'the rail is too low for the block to hold state' (axis 2); DUT netlist spliced byte-identical
- **Evidence kind**: UNMODIFIED assembly -- the DUT netlist is spliced byte-identical; only the supply stimulus differs.
- **Claim**: Issue #117 (child of #106; completes the porting-plan Sec3.5 scope next to brownout-top) -- NOT a spec claim: no ratified numeric glitch envelope exists (DR-003 Sec8) and no gf180mcu number is used. Two glitch classes are stimulated, graded and summarised SEPARATELY on the committed design/netlist/temp_por_top.spice (bias_core + temp_core + por_comparator + por_output_chain, real shared IBIAS node, real RESETn -> temp_core.EN feedback, no ideal bias/sensor substitution, PTAT/CTAT open, committed XMN1 L=20 W=0.42, no retired diagnostic edit): (A) por_raw_inject -- a finite-impedance pulse injected into the POR_RAW node through an instrument element spliced into the DUT subckt, so it is INSTRUMENTED-assembly evidence, not as-drawn; the comparator stays connected and no-injection controls are retained; (B) vdd_level -- a symmetric-edge supply glitch on the UNMODIFIED assembly. Each is run across {tt,ss,ff,sf,fs} x {-40,27,125 C} x {2.97,3.30,3.63 V} starting supplies and graded from full-resolution RESETn/POR_RAW/VDD/IBIAS-node waveforms and the explicit delivered bias branch current (sim/glitch-top/glitch_checker.py). A completed simulation is not a behavioural PASS; failed cells are evidence.
- **Netlist provenance**: schematic (`sim/glitch-top/testbench/tb_temp_por_glitch.sch (DUT: design/netlist/temp_por_top.spice, the committed export of design/temp_por_top.sch; class por_raw_inject adds two instrument lines, see injection)`)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `7c13b5bc` on `feature/issue-698` (clean working tree)
- **Simulation source commit** (grid submitted from): `ada887b67537d73b315920a84e459ca0b8e38598` (dirty at submit: False; pushed to a remote branch at submit: True)
- **Grading source commit**: `7c13b5bcb6d3970503c6ea60273fac5b6cbd12f2` (dirty at grading: False; pushed: False)
- **Deck inputs between the two commits** (`design/netlist`, `sim/glitch-top/testbench`, `sim/spiceinit`, `sim/pdk.json`): identical
- **Submitted netlist vs fleet report sha256**: 2 of 2 compared pair(s) match
- **Fleet runner**: klt `0.10.0` / `ngspice-47` (client klt `klt 0.10.8.dev231+g8dc62a87db67`); client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used
- **Host tool caveat**: only the testbench is netlisted by xschem here; the DUT is spliced from the committed design/netlist/temp_por_top.spice (host xschem leaves expr() parameters unevaluated)
- **Corner matrix**: process tt, ss, ff, sf, fs; temperature -40 C, 27 C, 125 C; starting supply 2.97 V, 3.30 V, 3.63 V
- **Declared**: 9 request(s) x 45 = 405 points; 2 request(s) with a fleet job id; 90 points graded, 315 NOT_COVERED (never counted as covered).
- **PTAT/CTAT loading**: open; RESETn unloaded; no ideal bias/sensor substitution; committed XMN1 L=20 W=0.42, no diagnostic edits.

## Measurement definitions (exploratory; none is a ratified bound)
- **levels**: V_IL = 0.2 vf, V_IH = 0.8 vf, V_MID = 0.5 vf, V_MUST = 0.5 vf (vf = the point's starting supply)
- **assertion**: RESETn falls through V_IL starting from HIGH at t0 (Schmitt).  assertion_rail_limited is recorded when VDD itself was <= V_IL at that instant (the output could not stay high regardless of the comparator).  Release = RESETn rises through V_IH.
- **detectability**: a dip is 'required-to-assert' when VDD spends >= 50 us below V_MUST (piecewise-linear dwell from the full-resolution VDD).  Dips that are not required may assert or not -- both are recorded, neither fails -- but an assertion must still recover.
- **expectation**: Per stimulus, stated in every point: class A from the full-resolution POR_RAW dwell below V_MID -- < 50 us (D_REJ) calls for REJECTION (RESETn must stay above V_IL), >= 1 ms (D_REQ) calls for ASSERTION (must assert, then release), in between assertion is optional but must release; no-injection control calls for no assertion. Class B from the VDD dwell below V_MUST -- >= 50 us (T_REQ) calls for assertion, otherwise optional; rail_collapse (VDD <= V_IL) and dwell_rejection_visible (POR_RAW fell, RESETn did not assert) are recorded. D_REJ/D_REQ are exploratory definitions, not claims about the design's dwell.
- **baseline**: viable when, before t0: exactly one RESETn release and no re-assert, RESETn >= V_IH and POR_RAW >= V_MID over the 2 ms before t0, delivered bias branch current > 0 with peak-to-peak <= 5 % of its mean. Otherwise UNRESOLVED (detected codes are kept in 'detected_codes_ungraded').
- **recovery**: VDD recovered when >= 0.98 vf after the recovery edge starts; an assertion beginning later is reassert_after_recovery; two or more assertions are reassert_chatter; RESETn must be >= V_IH over the last 1 ms.
- **delivered bias**: explicit measurement: drain current [id] of bias_core XMPIB (PMOS whose drain IS the IBIAS node), saved by the testbench as .save @m.xdut.xbias.xmpib.msky130_fd_pr__pfet_g5v0d10v5[id] and appearing in the klt waveform as i(@m.xdut.xbias.xmpib.msky130_fd_pr__pfet_g5v0d10v5[id]). Sign: ngspice BSIM4 reports id POSITIVE for normal conduction in both polarities (established by the brownout-top local probe: XMPIB id ~0.78 uA equals the sum of the consumer diode devices' ids), so the delivered branch current is +id and must be positive at baseline (else NONPHYSICAL). The consumer-side diode devices (comparator, output chain, temp_core XMBD [id]) are saved; their sum over the delivered current at the end is recorded. The IBIAS NODE voltage is recorded separately and never used as a current. End/baseline ratio band [0.8, 1.25] else FAIL bias_not_recovered.
- **resolution**: max sample gap from t0-10 us to glitch end+100 us must be <= min(20 us, width/5, edge/8) for class A (0.1 % float tolerance) and the brown-out rule min(20 us, hold/5, edge/10) for class B AND the sampled drive (VDD for B, GINJ and VDD for A) must match the declared stimulus (VDD within 20 mV, GINJ within 0.02); class A additionally needs the injection to take POR_RAW below V_MID (else the dwell was not exercised -> UNRESOLVED). Otherwise a point with no detected failure is UNRESOLVED, not PASS.
- **physicality**: every saved node within [-0.3 V, vf+0.5 V] for t>0, settled supply current -i(BVDD) > 0, delivered bias positive at baseline. Violation -> NONPHYSICAL (cannot PASS; behavioural verdict not graded).
- **verdicts**: ERROR (missing waveform / channel / non-finite data / convergence, model or backend error) > NONPHYSICAL > UNRESOLVED (unviable baseline, truncated, sparse, stimulus mismatch) > FAIL (resolved physical failure, with trace evidence) > PASS.  NOT_COVERED marks points whose request was never submitted, was refused by the fleet, or has no report; they are counted as uncovered, never as PASS.
- **deck attribution**: each point's retrieved input deck must carry this experiment's banner and request tag, the committed XMN1 L=20 W=0.42, no diagnostic marker, the class's injection element exactly when the class is por_raw_inject, and the declared .param line; otherwise ERROR deck_attribution (a point can never be credited to the wrong DUT/class).
- **stimulus**: Common: power-up ramp min(vf, rup*t) from a physical 0 V, then glitch at t0. Class vdd_level: V(VDD) = min(vf, rup*t) - ex*(clip01((t-t0)*s/ex) - clip01((t-t0-ex/s-th)*s/ex)), ex = max(vf - vlow, 0), symmetric slews sf = sr = s, hold th at the floor (the brown-out BVDD source with sf = sr; SPICE twin of brownout_checker.vdd_expected). Class por_raw_inject: V(VDD) = min(vf, rup*t) only; GINJ g(t) = gen*(clip01((t-t0)/te) - clip01((t-t0-te-tw)/te)). Width tw is the FLAT-TOP width; the full pulse is tw + 2te at the base and tw + te at half amplitude. Control: gen = 0 (class A) / vlow = 99 (class B).
- **observation**: 8 ms after the glitch ends (class A: end of the GINJ fall edge; class B: end of the recovery edge, at the largest starting supply): 1.9x the slowest observed release delay (4.3 ms). A shorter record is truncated -> UNRESOLVED unless a failure is already detected.
- **grid**: Floors as in brownout-top (2.0 V shallow, 1.2 V below half supply, 0.4 V below V_IL at every starting supply) so the two experiments are comparable; holds 20 us and 200 us are the short-glitch decade that brown-out (>= 10 us at slews 2/50 kV/s) did not isolate; symmetric edges at 50 kV/s (~20-50 us per edge), varied one factor at a time at the center to 20 and 200 kV/s (a 200 kV/s edge to 1.2 V is ~9 us; tmax 1.1 us). Faster edges (1 MV/s class) need tmax <= 50 ns and are a declared expansion.
- **expansion policy**: No envelope is claimed. Expansion is a NEW record, never an edit: (a) where a PASS<->FAIL (or reject<->assert) boundary appears between adjacent levels on any axis, add the midpoint level on that axis at the affected corners only; (b) edges faster than 10 us (class A) / slews above 200 kV/s (class B) need a cost estimate first; (c) widths outside 20 us - 2 ms, RINJ between/outside {1k, 30k}, floors between the three levels only with a stated reason; (d) repeated glitches, glitches before the baseline is released, ll/hh passive skew and mismatch Monte Carlo are not in this increment. Any post-hoc addition is labelled as such in its record.
- **trace storage**: committed traces are change-triggered (dV >= 2 mV on VDD/RESETn/POR_RAW/IBIAS node, delivered bias or injection current moved >= 2 % of its maximum, GINJ moved >= 0.01, or a 1 ms anchor); RESETn assertion/release counts are re-derived from the stored trace and compared with the full-resolution result per point.

## Outcome totals (this class only)
| PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED | NOT_COVERED |
|---|---|---|---|---|---|
| 22 | 5 | 0 | 63 | 0 | 315 |

Failure codes (graded points): {'reassert_after_recovery': 5}

NONPHYSICAL breakdown (a point may count in several rows): {'pre-glitch node violation': 38, 'post-glitch node violation': 25, 'supply current reversed at end': 30, 'supply current reversed at baseline': 26, 'NONPHYSICAL total': 63}

## Per-corner summary (all requests of this class, per PVT corner)
| corner | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED | NOT_COVERED |
|---|---|---|---|---|---|---|
| tt_-40c_2.97v | 1 | 0 | 0 | 1 | 0 | 7 |
| tt_27c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| tt_125c_2.97v | 1 | 1 | 0 | 0 | 0 | 7 |
| tt_-40c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| tt_27c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| tt_125c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| tt_-40c_3.63v | 1 | 0 | 0 | 1 | 0 | 7 |
| tt_27c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| tt_125c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| ss_-40c_2.97v | 1 | 0 | 0 | 1 | 0 | 7 |
| ss_27c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| ss_125c_2.97v | 1 | 1 | 0 | 0 | 0 | 7 |
| ss_-40c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| ss_27c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| ss_125c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| ss_-40c_3.63v | 1 | 0 | 0 | 1 | 0 | 7 |
| ss_27c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| ss_125c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_-40c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_27c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_125c_2.97v | 1 | 1 | 0 | 0 | 0 | 7 |
| ff_-40c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_27c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_125c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| ff_-40c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_27c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| ff_125c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| sf_-40c_2.97v | 1 | 0 | 0 | 1 | 0 | 7 |
| sf_27c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| sf_125c_2.97v | 1 | 1 | 0 | 0 | 0 | 7 |
| sf_-40c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| sf_27c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| sf_125c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| sf_-40c_3.63v | 1 | 0 | 0 | 1 | 0 | 7 |
| sf_27c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| sf_125c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| fs_-40c_2.97v | 1 | 0 | 0 | 1 | 0 | 7 |
| fs_27c_2.97v | 0 | 0 | 0 | 2 | 0 | 7 |
| fs_125c_2.97v | 1 | 1 | 0 | 0 | 0 | 7 |
| fs_-40c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| fs_27c_3.30v | 0 | 0 | 0 | 2 | 0 | 7 |
| fs_125c_3.30v | 1 | 0 | 0 | 1 | 0 | 7 |
| fs_-40c_3.63v | 1 | 0 | 0 | 1 | 0 | 7 |
| fs_27c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |
| fs_125c_3.63v | 0 | 0 | 0 | 2 | 0 | 7 |

## Per-request fleet submissions and outcome counts
| request | kind | floor V | hold s | slew V/s | - | tstop ms | tmax us | fleet outcome | job id | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED | NOT_COVERED |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vdd_cube_v2_h2em05_s50000 | cube | 2 | 2e-05 | 50000 | - | 16.09 | 1.62 | pass | klt-sim-f164c2c4ece9 | 17 | 5 | 0 | 23 | 0 | 0 |
| vdd_cube_v2_h0.0002_s50000 | cube | 2 | 0.0002 | 50000 | - | 16.27 | 1.62 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_cube_v1.2_h2em05_s50000 | cube | 1.2 | 2e-05 | 50000 | - | 16.12 | 2.95 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_cube_v1.2_h0.0002_s50000 | cube | 1.2 | 0.0002 | 50000 | - | 16.3 | 2.95 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_cube_v0.4_h2em05_s50000 | cube | 0.4 | 2e-05 | 50000 | - | 16.15 | 3.33 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_cube_v0.4_h0.0002_s50000 | cube | 0.4 | 0.0002 | 50000 | - | 16.33 | 4.28 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_slew_v1.2_h0.0002_s20000 | slew | 1.2 | 0.0002 | 20000 | - | 16.44 | 7.38 | pass | klt-sim-567c01465408 | 5 | 0 | 0 | 40 | 0 | 0 |
| vdd_slew_v1.2_h0.0002_s200000 | slew | 1.2 | 0.0002 | 200000 | - | 16.22 | 0.738 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |
| vdd_control | control | 99 | 2e-05 | 50000 | - | 16.02 | 10 | NOT SUBMITTED / no report | None | 0 | 0 | 0 | 0 | 0 | 45 |

## Per-point table
Columns: outcome; call = what the stimulus calls for; detectability dwell; asserts (+VDD at assertion for VDD-level; `*` rail-limited); t_assert/t_release ms; spurious releases; baseline; delivered bias (+id of XMPIB, uA) baseline/min/end; IBIAS node V baseline/min; injection or regime observation; max sample gap vs required (us); note.

### vdd_cube_v2_h2em05_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.599/0.00183/0.599 | 0.882/0.633 | - | 1.62/1.94 |  |
| tt_27c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.776/0.00343/0.776 | 0.808/0.508 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] |
| tt_125c_2.97v | FAIL | assertion_optional | VDD dwell<V_MUST 0 us | 1 VDD@assert 2.970 | 8.06/10.273 | 0 | ok | 1.04/0.00684/1.04 | 0.702/0.332 | - | 1.62/1.94 | reassert_after_recovery |
| tt_-40c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.61/0.00123/0.61 | 0.883/0.615 | - | 1.62/2.6 |  |
| tt_27c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.787/0.00246/0.787 | 0.808/0.489 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] |
| tt_125c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.05/0.0049/1.05 | 0.703/0.308 | - | 1.62/2.6 |  |
| tt_-40c_3.63v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.62/0.000816/0.62 | 0.884/0.579 | - | 1.62/3.26 |  |
| tt_27c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.799/0.00176/0.799 | 0.809/0.469 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| tt_125c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.07/0.00367/1.07 | 0.704/0.283 | - | 1.62/3.26 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_-40c_2.97v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.596/0.00179/0.596 | 0.909/0.659 | - | 1.62/1.94 |  |
| ss_27c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.773/0.00334/0.773 | 0.835/0.534 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat)] supply-current-reversed(end) |
| ss_125c_2.97v | FAIL | assertion_optional | VDD dwell<V_MUST 0 us | 1 VDD@assert 2.969 | 8.06/10.391 | 0 | ok | 1.04/0.00675/1.04 | 0.730/0.363 | - | 1.62/1.94 | reassert_after_recovery |
| ss_-40c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.607/0.00121/0.607 | 0.910/0.642 | - | 1.62/2.6 |  |
| ss_27c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.785/0.00242/0.785 | 0.836/0.515 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat)] |
| ss_125c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.05/0.00484/1.05 | 0.731/0.337 | - | 1.62/2.6 |  |
| ss_-40c_3.63v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.617/0.000808/0.617 | 0.911/0.605 | - | 1.62/3.26 |  |
| ss_27c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.796/0.00174/0.796 | 0.836/0.496 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] |
| ss_125c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.06/0.00368/1.06 | 0.731/0.314 | - | 1.62/3.26 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ff_-40c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.601/0.00188/0.601 | 0.855/0.607 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat)] |
| ff_27c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.778/0.00351/0.778 | 0.780/0.482 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.na),v(xdut.xtemp.nb)] |
| ff_125c_2.97v | FAIL | assertion_optional | VDD dwell<V_MUST 0 us | 1 VDD@assert 2.970 | 8.0653/10.338 | 0 | ok | 1.04/0.00689/1.04 | 0.674/0.303 | - | 1.62/1.94 | reassert_after_recovery |
| ff_-40c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.613/0.00126/0.613 | 0.856/0.589 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat)] |
| ff_27c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.79/0.0025/0.79 | 0.781/0.462 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] |
| ff_125c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.06/0.00495/1.06 | 0.675/0.276 | - | 1.62/2.6 |  |
| ff_-40c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.624/0.000827/0.624 | 0.857/0.551 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ptat)] |
| ff_27c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.802/0.00176/0.802 | 0.782/0.442 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] |
| ff_125c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.07/0.00374/1.07 | 0.676/0.251 | - | 1.62/3.26 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| sf_-40c_2.97v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.594/0.00177/0.594 | 0.823/0.574 | - | 1.62/1.94 |  |
| sf_27c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.771/0.00329/0.771 | 0.748/0.447 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_2.97v | FAIL | assertion_optional | VDD dwell<V_MUST 0 us | 1 VDD@assert 2.970 | 8.0646/9.7579 | 0 | ok | 1.04/0.00669/1.04 | 0.642/0.262 | - | 1.62/1.94 | reassert_after_recovery |
| sf_-40c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.605/0.00118/0.605 | 0.823/0.554 | - | 1.62/2.6 |  |
| sf_27c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.783/0.0024/0.783 | 0.749/0.428 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.05/0.0048/1.05 | 0.643/0.233 | - | 1.62/2.6 |  |
| sf_-40c_3.63v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.616/0.000793/0.616 | 0.824/0.517 | - | 1.62/3.26 |  |
| sf_27c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.795/0.00171/0.795 | 0.750/0.408 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.06/0.00365/1.06 | 0.644/0.205 | - | 1.62/3.26 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| fs_-40c_2.97v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.603/0.0019/0.603 | 0.942/0.694 | - | 1.62/1.94 |  |
| fs_27c_2.97v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.78/0.00356/0.78 | 0.867/0.569 | - | 1.62/1.94 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_2.97v | FAIL | assertion_optional | VDD dwell<V_MUST 0 us | 1 VDD@assert 2.970 | 8.069/8.4309 | 0 | ok | 1.05/0.00696/1.05 | 0.761/0.396 | - | 1.62/1.94 | reassert_after_recovery |
| fs_-40c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.614/0.0013/0.614 | 0.942/0.676 | - | 1.62/2.6 |  |
| fs_27c_3.30v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.792/0.00255/0.792 | 0.868/0.549 | - | 1.62/2.6 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_3.30v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.06/0.00502/1.06 | 0.762/0.370 | - | 1.62/2.6 |  |
| fs_-40c_3.63v | PASS | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.625/0.00085/0.625 | 0.943/0.644 | - | 1.62/3.26 |  |
| fs_27c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 0.803/0.0018/0.803 | 0.869/0.529 | - | 1.62/3.26 | NONPHYSICAL pre-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_3.63v | NONPHYSICAL | assertion_optional | VDD dwell<V_MUST 0 us | 0 VDD@assert n/a | n/a/n/a | 0 | ok | 1.07/0.00377/1.07 | 0.763/0.350 | - | 1.62/3.26 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |

### vdd_cube_v2_h0.0002_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_cube_v1.2_h2em05_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_cube_v1.2_h0.0002_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_cube_v0.4_h2em05_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_cube_v0.4_h0.0002_s50000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_slew_v1.2_h0.0002_s20000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 2 VDD@assert 1.393 | 8.0789/8.3609 | 0 | ok | 0.599/0.000161/0.599 | 0.882/0.489 | - | 7.38/8.85 | NONPHYSICAL post-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| tt_27c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.239 | 8.0882/10.542 | 0 | ok | 0.776/0.000383/0.776 | 0.808/0.000 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| tt_125c_2.97v | PASS | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.282 | 8.0844/10.6 | 0 | ok | 1.04/0.000869/1.04 | 0.702/0.000 | - | 7.38/8.85 |  |
| tt_-40c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.412 | 8.0944/8.3918 | 0 | ok | 0.61/0.000118/0.61 | 0.883/0.445 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| tt_27c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.258 | 8.1021/8.3897 | 0 | ok | 0.787/0.000313/0.787 | 0.808/-0.000 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| tt_125c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.235 | 8.105/10.868 | 0 | ok | 1.05/0.000671/1.05 | 0.703/0.000 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| tt_-40c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 2 VDD@assert 1.437 | 8.1097/8.4228 | 0 | ok | 0.62/8.41e-05/0.62 | 0.884/0.002 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(ptat),v(xdut.xbias.na)] supply-current-reversed(end) |
| tt_27c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.267 | 8.1188/9.8858 | 0 | ok | 0.799/0.000275/0.799 | 0.809/0.000 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| tt_125c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.406 | 8.1112/11.12 | 0 | ok | 1.07/0.000627/1.07 | 0.704/0.000 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_-40c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 2 VDD@assert 1.453 | 8.0759/8.3612 | 0 | ok | 0.596/0.000161/0.596 | 0.909/0.518 | - | 7.38/8.85 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_27c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.287 | 8.0841/10.686 | 0 | ok | 0.773/0.000327/0.773 | 0.835/-0.000 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] |
| ss_125c_2.97v | PASS | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.200 | 8.102/10.712 | 0 | ok | 1.04/0.000793/1.04 | 0.730/0.000 | - | 7.38/8.85 |  |
| ss_-40c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.474 | 8.0913/8.392 | 0 | ok | 0.607/0.00012/0.607 | 0.910/0.476 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_27c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 2 VDD@assert 1.299 | 8.1/8.3899 | 0 | ok | 0.785/0.00027/0.785 | 0.836/-0.000 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] |
| ss_125c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.298 | 8.1001/10.985 | 0 | ok | 1.05/0.000643/1.05 | 0.731/0.000 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_-40c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.484 | 8.1073/8.423 | 0 | ok | 0.617/8.44e-05/0.617 | 0.911/0.000 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ss_27c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 3.600 | 8.0015/n/a | 0 | UNREADY | 0.000152/1.07e-05/0.000107 | 0.391/-0.200 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xbias.nb),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| ss_125c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.364 | 8.1133/11.227 | 0 | ok | 1.06/0.000607/1.06 | 0.731/0.000 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ff_-40c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.339 | 8.0815/8.3606 | 0 | ok | 0.601/0.000166/0.601 | 0.855/0.463 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] supply-current-reversed(end) |
| ff_27c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 2.598 | 8.3584/10.404 | 0 | ok | 0.778/0.000349/0.778 | 0.780/0.000 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] |
| ff_125c_2.97v | PASS | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.261 | 8.0862/10.478 | 0 | ok | 1.04/0.000846/1.04 | 0.674/0.000 | - | 7.38/8.85 |  |
| ff_-40c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.367 | 8.0966/8.3915 | 0 | ok | 0.613/0.00012/0.613 | 0.856/0.395 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] supply-current-reversed(end) |
| ff_27c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.205 | 8.1087/10.686 | 0 | ok | 0.79/0.00029/0.79 | 0.781/-0.000 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] |
| ff_125c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.363 | 8.0969/10.731 | 0 | ok | 1.06/0.000691/1.06 | 0.675/0.000 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| ff_-40c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.383 | 8.1123/9.7826 | 0 | ok | 0.624/0.000133/0.624 | 0.857/-0.000 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] supply-current-reversed(end) |
| ff_27c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 2 VDD@assert 1.221 | 8.1232/8.4204 | 0 | ok | 0.802/0.000231/0.802 | 0.782/-0.002 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| ff_125c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.481 | 8.1074/10.972 | 0 | ok | 1.07/0.000623/1.07 | 0.676/0.000 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| sf_-40c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.525 | 8.0723/8.3628 | 0 | ok | 0.594/0.000152/0.594 | 0.823/0.436 | - | 7.38/8.85 | NONPHYSICAL post-dip [v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_27c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 2 VDD@assert 1.367 | 8.0802/8.3606 | 0 | ok | 0.771/0.000322/0.771 | 0.748/0.000 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_2.97v | PASS | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.251 | 8.0872/10.087 | 0 | ok | 1.04/0.00095/1.04 | 0.642/0.000 | - | 7.38/8.85 |  |
| sf_-40c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.546 | 8.0877/8.3936 | 0 | ok | 0.605/0.000154/0.605 | 0.823/-0.002 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] supply-current-reversed(end) |
| sf_27c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 2 VDD@assert 1.380 | 8.096/8.3912 | 0 | ok | 0.783/0.000297/0.783 | 0.749/-0.000 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.385 | 8.0958/10.319 | 0 | ok | 1.05/0.000675/1.05 | 0.643/0.000 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| sf_-40c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.570 | 8.103/9.3924 | 0 | ok | 0.616/8.46e-05/0.616 | 0.824/0.334 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_27c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.397 | 8.1116/8.4219 | 0 | ok | 0.795/0.000218/0.795 | 0.750/-0.028 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| sf_125c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.342 | 8.1144/10.528 | 0 | ok | 1.06/0.000617/1.06 | 0.644/0.000 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na)] supply-current-reversed(end) |
| fs_-40c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.254 | 8.0858/8.3592 | 0 | ok | 0.603/0.000163/0.603 | 0.942/0.521 | - | 7.38/8.85 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| fs_27c_2.97v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 2.239 | 8.3404/11.992 | 0 | ok | 0.78/0.000342/0.78 | 0.867/0.000 | - | 7.38/8.85 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_2.97v | PASS | assertion_required | VDD dwell<V_MUST 228 us | 1 VDD@assert 1.200 | 8.1441/11.313 | 0 | ok | 1.05/0.000781/1.05 | 0.761/0.000 | - | 7.38/8.85 |  |
| fs_-40c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.279 | 8.101/8.3902 | 0 | ok | 0.614/0.000121/0.614 | 0.942/0.505 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| fs_27c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 2.927 | 8.3913/10.139 | 0 | ok | 0.792/0.000294/0.792 | 0.868/0.000 | - | 7.38/10.5 | NONPHYSICAL pre-dip [v(ctat),v(ptat),v(xdut.xbias.na),v(xdut.xtemp.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_3.30v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 245 us | 1 VDD@assert 1.200 | 8.1275/11.648 | 0 | ok | 1.06/0.000673/1.06 | 0.762/0.000 | - | 7.38/10.5 | NONPHYSICAL post-dip [v(xdut.xbias.na)] |
| fs_-40c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 2 VDD@assert 1.301 | 8.1164/8.4213 | 0 | ok | 0.625/8.74e-05/0.625 | 0.943/0.464 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na)] supply-current-reversed(end) |
| fs_27c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 2.320 | 8.3775/10.536 | 0 | ok | 0.803/0.00024/0.803 | 0.869/-0.000 | - | 7.38/12.1 | NONPHYSICAL pre-dip [v(ptat),v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |
| fs_125c_3.63v | NONPHYSICAL | assertion_required | VDD dwell<V_MUST 261 us | 1 VDD@assert 1.248 | 8.1204/11.948 | 0 | ok | 1.07/0.000627/1.07 | 0.763/0.000 | - | 7.38/12.1 | NONPHYSICAL post-dip [v(xdut.xbias.na),v(xdut.xtemp.nb)] supply-current-reversed(end) |

### vdd_slew_v1.2_h0.0002_s200000
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

### vdd_control
| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| tt_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ss_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| ff_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| sf_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_-40c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_27c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_2.97v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.30v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |
| fs_125c_3.63v | NOT_COVERED | - | - | - | - | - | - | - | - | - | - | NOT SUBMITTED / no report |

## Fleet submit failures / refusals (recorded, no local fallback)
- `vdd_cube_v2_h0.0002_s50000`: NOT SUBMITTED / no report
- `vdd_cube_v1.2_h2em05_s50000`: NOT SUBMITTED / no report
- `vdd_cube_v1.2_h0.0002_s50000`: NOT SUBMITTED / no report
- `vdd_cube_v0.4_h2em05_s50000`: NOT SUBMITTED / no report
- `vdd_cube_v0.4_h0.0002_s50000`: NOT SUBMITTED / no report
- `vdd_slew_v1.2_h0.0002_s200000`: NOT SUBMITTED / no report
- `vdd_control`: NOT SUBMITTED / no report

## Absent coverage (stated, not hidden)
- The initial grid is exploratory and bounded (see experiment.json grid.not_covered); no glitch-immunity envelope is claimed or ratified (DR-003 Sec8). The expansion policy is declared in the manifest.
- Edge/slew is varied one-factor-at-a-time around the center point only, not crossed with the full cube.
- ll/hh passive skew and mismatch Monte Carlo are not exercised; PTAT/CTAT are open; no post-layout parasitics; default solver settings only.
- temp_core startup artifacts of #86 are not presumed fixed: an affected point shows up as an UNRESOLVED baseline, a NONPHYSICAL node or an ERROR, not as a PASS.
- The POR_RAW-domain injection class is a separate record; a VDD-level result says nothing about the deglitch dwell in isolation.

## Notes
Scope (issue #698): the two requests holding the class-B points the issue names (`vdd_cube_v2_h2em05_s50000` `sf_-40c_3.30v`, `vdd_slew_v1.2_h0.0002_s20000` `ss_-40c_2.97v`), run on a deck generated from the CURRENT design: the live testbench netlisted by `klt netlist` and `design/netlist/temp_por_top.spice` with its included `bias_core.spice` as committed at the simulation source commit (the #455 OK-detector resize and XRT length; `design/netlist` differs from the saved records' circuit revision in `bias_core.spice`, `por_output_chain.spice` and `temp_por_top.spice`). The other seven requests of the class were not run and are NOT_COVERED here; this record is not a like-for-like successor of the record it names (different circuit), and the point-level reading against the saved historical-deck values is in the solver-disposition record of the same change.

## Links
- testbench: `sim/glitch-top/testbench/tb_temp_por_glitch.sch`
- manifest: `sim/glitch-top/experiment.json`
- driver: `sim/glitch-top/run_glitch_campaign.py`
- checker: `sim/glitch-top/glitch_checker.py`
- netlist_snapshots: `sim/glitch-top/netlist-snapshots/20261220-051959-7c13b5bc-vdd_level-current-design-698/`
- artifact_manifest: `manifests/artifacts/glitch-top-20261220-051959-7c13b5bc-vdd_level-current-design-698.manifest.json`
- artifact_summary: `manifests/artifacts/glitch-top-20261220-051959-7c13b5bc-vdd_level-current-design-698.summary.md`
- json: `sim/glitch-top/records/20261220-051959-7c13b5bc-vdd_level-current-design-698.json`
- record: `sim/glitch-top/records/20261220-051959-7c13b5bc-vdd_level-current-design-698.md`
- **Timestamp / author**: 2026-12-20T05:19:59Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261220-010140-be5276e9-vdd_level

Written by `sim/glitch-top/run_glitch_campaign.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
