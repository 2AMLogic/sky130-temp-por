# Correction note for `README.md` (2026-11-29, issue #550)

Sibling file: `README.md` in this directory is a committed, append-only record and is left unedited (see `layout/temp_por_top/pex/README.md`: records are append-only). This file carries the dated correction instead.

**Correction.** `README.md` and every earlier record are unedited.
Two sentences are inaccurate as written; neither changes a measured value or
the conclusion, and the three-leg comparison stands, because `tb.spice` is
byte-identical on all three legs (the "Reproducibility" digest).

1. **"No other option is set ... so the solver is the ngspice default"**
   ("The three decks differ in one line"). The testbench this record ships
   sets two solver options, `inputs/tb.spice` line 24:
   `.options method=gear trtol=50`. All three decks include that file (line 2
   of each), so the option is identical on all three legs, and no other
   `.options` card is in the decks or the three DUT netlists. Neither value
   is ngspice's default: on this record's engine (ngspice-47), a two-element
   scratch deck (not committed), run on 2026-11-29 with `op` then `option`
   in its control block, prints `Integration Method = TRAPEZOIDAL` and
   `trtol = 7.000000` with no `.options` card, and `Integration Method = GEAR`
   and `trtol = 50.000000` with this one. The "ngspice default" claim holds
   for the **linear solver** only: all three logs read `Using SPARSE 1.3 as
   Direct Linear Solver` (`runs/ss-ext-run.txt` line 28,
   `runs/ss-sch-run.txt` line 9, `runs/ss-sch-01v8swap-run.txt` line 56), and
   the same probe prints `Sparse 1.3` with and without the card. The
   comparison is unaffected: the three legs are identically configured, both
   aborts occur at the initial operating point (`Transient op failed`,
   `No. of Data Rows : 0`) before any transient step is integrated, and the
   same option is in the grid's committed testbenches
   (`../grid/artifacts/00-request-ramp.schematic-dut-testbench.spice` and
   `00-request-ramp.extracted-dut-testbench.spice`: this `tb.spice` plus one
   `.include` line), so the grid row the `ss-sch` run matches (`2.86202 ms`)
   carries it too.
2. **"a demonstrated cause of the 27 group-B rows at `ss/3.300V/27C`"**
   ("What this establishes", item 2). That corner carries 3 of the 27 rows,
   and this deck re-measures the ramp testbench only. The three
   `ss/3.300V/27C` rows in `../grid/klt-pex.report.json` are:

   | spec_row | error code | singular node |
   |---|---|---|
   | `request-ramp.t_release_v_ih` | `singular_matrix` | `xdut.ptat_trim__t0` |
   | `request-ramp.vdd_at_release` | `singular_matrix` | `xdut.ptat_trim__t0` |
   | `request-iq-por.iq_por_settled` | `singular_matrix` | `xdut.sns` |

   Restated: the model substitution is a **demonstrated** cause of the two
   `request-ramp` rows at `ss/3.300V/27C`. The `request-iq-por` row at that
   corner (a different testbench with a different reported singular node; not
   re-measured here, as "Reconciliation with the references" already says)
   and the 24 rows at the other eight `ss` corners are a **candidate** cause,
   inferred, not measured.
