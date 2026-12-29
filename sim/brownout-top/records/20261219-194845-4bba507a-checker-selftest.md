# Record 20261219-194845-4bba507a-checker-selftest

- **Record ID**: 20261219-194845-4bba507a-checker-selftest
- **Experiment**: `brownout-top` -- checker self-test
- **Claim**: proves `brownout_checker.py` produces PASS / FAIL / ERROR / NONPHYSICAL / UNRESOLVED with the intended precedence on controlled synthetic waveforms with known answers (a clean recovery and a no-dip control PASS, so the checker is not vacuous). No simulation is involved.
- **Repo state**: `4bba507a` on `feature/issue-680` (clean working tree)

- **Predecessor** (`supersedes`): `20261010-222928-0265c45-checker-selftest` (written 2026-10-10T22:29:28Z by ci@loom.test at `0265c45`, overall PASS): its verdict is shown per case below -- 16 of 16 case(s) with the same verdict, 0 changed, 0 case(s) of this run the predecessor does not list.

| case | predecessor | expected | got | failure codes | ok |
|---|---|---|---|---|---|
| recovery_ok | PASS | PASS | PASS | - | yes |
| missed_assertion | FAIL | FAIL | FAIL | missed_assertion | yes |
| premature_release | FAIL | FAIL | FAIL | premature_release | yes |
| reassert_chatter | FAIL | FAIL | FAIL | reassert_chatter, reassert_after_recovery | yes |
| no_recovery | FAIL | FAIL | FAIL | no_recovery | yes |
| bias_not_recovered | FAIL | FAIL | FAIL | bias_not_recovered | yes |
| truncated_observation | UNRESOLVED | UNRESOLVED | UNRESOLVED | - | yes |
| truncated_no_release | UNRESOLVED | UNRESOLVED | UNRESOLVED | - | yes |
| sparse_samples | UNRESOLVED | UNRESOLVED | UNRESOLVED | - | yes |
| nonphysical_node | NONPHYSICAL | NONPHYSICAL | NONPHYSICAL | - | yes |
| missing_current_channel | ERROR | ERROR | ERROR | - | yes |
| unready_baseline | UNRESOLVED | UNRESOLVED | UNRESOLVED | - | yes |
| nodip_control_ok | PASS | PASS | PASS | - | yes |
| nodip_control_spurious_assertion | FAIL | FAIL | FAIL | spurious_assertion_control, reassert_after_recovery | yes |
| shallow_dip_not_required | PASS | PASS | PASS | - | yes |
| short_hold_ok | PASS | PASS | PASS | - | yes |

**Overall: PASS**

- **Timestamp / author**: 2026-12-19T19:48:45Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261010-222928-0265c45-checker-selftest

Written by `sim/brownout-top/run_brownout_campaign.py selftest`. Append-only.
