"""Re-qualification chain check for the supply-ramp evidence under the current pin (issue #677).

Reads committed evidence only: the JSON twins under ``records/``, the frozen decks under
``netlist-snapshots/``, ``sim/pdk.json`` and the artifact manifests.  Nothing is
simulated, no fleet is contacted and no record is written.  Each test pins one line of
the #677 reconciliation so the chain cannot silently regress:

  * every old-pin record the issue cited is superseded at the pin by a complete record
    (8 rates x 45 PVT points), and the *worker* -- not the client -- stamped the pin on
    every fleet job;
  * the three batches the fleet refused in PR #705 (as-drawn ``r500``, ``diag-mn1-l20``
    ``r50000``, original-card ``r500``) ran in PR #723 with a returned worker report,
    and the ``r1000``/``r500`` half-rate pairs the refused ``r500`` left ungraded are
    now graded;
  * the frozen decks are the same bytes in the predecessor, the PR #705 partial and the
    PR #723 head, so across each pair the circuit is held and the pin is the variable;
  * the re-assertion diagnosis is tied to the as-drawn campaign it diagnoses (source
    record, base-deck sha256, the reproduced point's release time to every digit);
  * the one original-tolerance exceedance (``r500000`` / fs / -40 C / 3.30 V, release
    delay ratio 1.2555 against the retained [0.8, 1.25] band) is dispositioned by the
    release-delay diagnosis chain, and nothing else moved outside the retained
    tolerances against the old-pin predecessors.

Run: python3 -I sim/supply-ramp-top/test_requalification_chain.py
"""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RECORDS = HERE / "records"
SNAPSHOTS = HERE / "netlist-snapshots"
PIN = json.loads((REPO / "sim" / "pdk.json").read_text())["open_pdks_commit"]

RATES = (1e6, 5e5, 1e5, 5e4, 1e4, 5e3, 1e3, 5e2)
PROCESS = ("tt", "ss", "ff", "sf", "fs")
TEMPERATURE = (-40, 27, 125)
SUPPLY = (2.97, 3.30, 3.63)
BAND = (0.8, 1.25)

# label -> (old-pin predecessor, PR #705 partial record, PR #723 head record, the rate the partial lacks)
CAMPAIGNS = {
    "as-drawn": ("20261010-015905-fbd6329", "20261220-033253-662609a0", "20261220-131121-604b257d", 5e2),
    "diag-mn1-l20": ("20261009-024607-285dd08", "20261220-040451-a3530dae", "20261220-132536-6068caca", 5e4),
    "original-card": ("20261009-024606-285dd08", "20261220-040040-a3530dae", "20261220-133607-dd95906c", 5e2),
}
WAVEFORM_CAMPAIGNS = ("as-drawn", "diag-mn1-l20")
XMN1 = {"as-drawn": "L=20 W=0.42", "diag-mn1-l20": "L=20 W=0.5", "original-card": "L=25 W=0.5"}

SELFTEST = ("20261009-012246-285dd08-checker-selftest", "20261220-021918-27b3f967-checker-selftest")
# old-pin diagnosis -> PR #705 partial (nothing ran) -> PR #723 head (13 cases submitted, 11 graded)
REASSERT = ("20261010-115058-392ad30-reassert-diagnosis", "20261220-041658-80b9dc0d-reassert-diagnosis",
            "20261220-133952-d81c4953-reassert-diagnosis")
REASSERT_SOURCE = CAMPAIGNS["as-drawn"][1]
REASSERT_POINT = "B_fs_27c_2p97v_5kVs"
REASSERT_BASE_CASE = f"{REASSERT_POINT}__base__r5000"
REASSERT_POINT_KEY = ("fs", 27, 2.97, 5e3)
REASSERT_UNGRADED = {("reltol1e-4", 5e3), ("trtol7", 1e4)}  # waveform_too_large, owned by #724

# first (local, every cell) -> fleet record -> three corrections; the last is the head
RELEASE_DELAY = ("20261220-134056-ad79c95a-release-delay-diagnosis", "20261220-155641-7ae96ecc-release-delay-diagnosis",
                 "20261220-162131-82d66e34-release-delay-diagnosis", "20261220-164824-bfde6b0e-release-delay-diagnosis",
                 "20261220-173208-069aeb42-release-delay-diagnosis", "20261220-185503-4a72ee99-release-delay-diagnosis")
EXCURSION = ("fs", -40, 3.30, 5e5)
EXCURSION_RATIO = 1.2555244728176536
EXCURSION_OLD_DELAY = 0.003741605192464135
EXCURSION_NEW_DELAY = 0.004697676886760329

# transition verdict changes against the old-pin predecessor, as (old, new, process, temp, supply, rate)
TRANSITION_FLIPS = {
    "as-drawn": {("PASS", "FAIL", "fs", -40, 3.3, 5e2), ("PASS", "FAIL", "fs", 27, 3.3, 5e5),
                 ("FAIL", "PASS", "ss", -40, 3.63, 5e5), ("PASS", "FAIL", "tt", 27, 3.63, 5e2)},
    "diag-mn1-l20": {("PASS", "FAIL", "ff", 27, 3.3, 5e4), ("PASS", "FAIL", "sf", 27, 2.97, 1e3),
                     ("PASS", "FAIL", "sf", 27, 3.3, 1e3), ("PASS", "FAIL", "sf", 27, 3.63, 1e3)},
}
MAX_VDD_AT_POR_RAW_DELTA_MV = {"as-drawn": 2.170, "diag-mn1-l20": 0.900}


def load(record_id):
    return json.loads((RECORDS / f"{record_id}.json").read_text())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rate_tag(rate):
    return {1e6: "r1e06", 5e5: "r500000", 1e5: "r100000", 5e4: "r50000", 1e4: "r10000", 5e3: "r5000", 1e3: "r1000", 5e2: "r500"}[rate]


def point_key(point):
    return (point["process"], point["temperature_c"], round(float(point["supply_v"]), 2), float(point["rate_v_per_s"]))


def points_at(record, rate):
    return [p for p in record["points"] if p["rate_v_per_s"] == rate]


def request_at(record, rate):
    (request,) = [r for r in record["requests"] if r["rate_v_per_s"] == rate]
    return request


def worker_stamp(request):
    return (request.get("runner_pdk") or {}).get("stamp_text") or ""


def campaign_point(record, key):
    (point,) = [p for p in record["points"] if point_key(p) == key]
    return point


def without_capacity_wait(request):
    request = json.loads(json.dumps(request))
    request.get("batch", {}).pop("capacity_wait_s", None)
    return request


def in_band(ratio):
    return ratio is not None and BAND[0] <= ratio <= BAND[1]


class CampaignChainTest(unittest.TestCase):
    def test_old_pin_predecessors_are_superseded_by_complete_records_at_the_pin(self):
        for label, (pred_id, _, head_id, _) in CAMPAIGNS.items():
            with self.subTest(campaign=label):
                pred, head = load(pred_id), load(head_id)
                self.assertNotEqual(pred["pdk"]["pinned_commit"], PIN)  # the pin really changed
                self.assertEqual(head["supersedes"], pred_id)
                self.assertEqual(head["pdk"]["pinned_commit"], PIN)
                self.assertEqual(head["pdk"]["installed_commit"], PIN)
                self.assertTrue(head["pdk"]["matches_pin"])
                self.assertEqual(head["pdk"]["fleet_matches_pin"], "match")
                self.assertEqual(head["pdk"]["fleet_pdk"], f"open_pdks {PIN}")
                m = head["matrix"]
                self.assertFalse(m["is_subset"])
                self.assertEqual((m["rates_v_per_s"], m["process"], m["temperature_c"], m["supply_v"]),
                                 (list(RATES), list(PROCESS), list(TEMPERATURE), list(SUPPLY)))
                self.assertEqual((m["n_points"], m["n_points_returned"], m["n_points_no_result"]), (360, 360, 0))
                self.assertEqual(len(head["points"]), 360)
                self.assertEqual(len(head["requests"]), len(RATES))
        old_id, new_id = SELFTEST
        self.assertEqual(load(new_id)["supersedes"], old_id)
        self.assertTrue(load(new_id)["overall_pass"])

    def test_the_three_refused_batches_ran_with_a_returned_worker_report(self):
        for label, (_, partial_id, head_id, refused) in CAMPAIGNS.items():
            with self.subTest(campaign=label, rate=refused):
                partial, head = load(partial_id), load(head_id)
                refused_request = request_at(partial, refused)
                self.assertIn("batch_no_capacity", refused_request["outcome"])
                self.assertNotIn("job_id", refused_request)  # klt failed before a report existed
                self.assertEqual(points_at(partial, refused), [])
                request = request_at(head, refused)
                self.assertTrue(request["job_id"].startswith("klt-sim-"))
                self.assertIn(request["state"], ("done", "failed"))
                self.assertEqual(request["corner_count"], 45)
                self.assertIn(PIN, worker_stamp(request))
                points = points_at(head, refused)
                self.assertEqual(len(points), 45)
                self.assertEqual(len({p["id"] for p in points}), 45)
                if label in WAVEFORM_CAMPAIGNS:
                    self.assertTrue(all(p["check"] is not None for p in points))
                else:
                    # the L=25 W=0.5 card has no sky130 bin at this pin either: a genuine
                    # simulation error with a returned worker report, not a refusal
                    self.assertEqual({p["outcome"] for p in points}, {"ERROR"})
                    self.assertEqual({p["error_class"] for p in points}, {"model_not_found"})
                self.assertFalse(any("batch_no_capacity" in r["outcome"] for r in head["requests"]))

    def test_every_fleet_job_was_stamped_by_the_worker_with_the_pin(self):
        for label, (_, _, head_id, _) in CAMPAIGNS.items():
            with self.subTest(campaign=label):
                head = load(head_id)
                n = len(head["requests"])
                self.assertEqual((head["pdk"]["fleet_pdk_jobs"], head["pdk"]["fleet_pdk_reporting"]), (n, n))
                for request in head["requests"]:
                    self.assertIn(PIN, worker_stamp(request))
                    self.assertEqual(request["runner_pdk"]["stamp_scope"], "executed")
        head = load(REASSERT[-1])
        self.assertEqual((head["pdk"]["fleet_pdk_jobs"], head["pdk"]["fleet_pdk_reporting"]), (13, 13))
        self.assertEqual(head["pdk"]["fleet_matches_pin"], "match")
        self.assertEqual(len(head["cases"]), 13)
        for case in head["cases"]:
            self.assertIn(PIN, worker_stamp(case))
            self.assertEqual(case["runner_pdk"]["stamp_scope"], "executed")

    def test_frozen_decks_are_the_same_bytes_in_predecessor_partial_and_head(self):
        for label, (pred_id, partial_id, head_id, _) in CAMPAIGNS.items():
            partial, head = (load(r) for r in (partial_id, head_id))
            for record in (partial, head):
                replay = record["archived_netlist_replay"]
                self.assertEqual(replay["source_record"], pred_id)
                self.assertTrue(replay["replayed_decks_match_snapshot"])
                self.assertEqual(record["experiment"]["archived_netlist"]["snapshot_record"], pred_id)
            variant = head["variant"]["name"]
            for rate in RATES:
                tag = rate_tag(rate)
                deck = f"{variant}_{tag}.spice"
                digests = {sha256(SNAPSHOTS / r / deck) for r in (pred_id, partial_id, head_id)}
                with self.subTest(campaign=label, deck=deck):
                    self.assertEqual(len(digests), 1, "the frozen deck differs between snapshots")
                    self.assertEqual(head["archived_netlist_replay"]["decks"][tag]["sha256"], digests.pop())
                    self.assertIn(XMN1[label], head["archived_netlist_replay"]["decks"][tag]["xmn1"])
                    self.assertEqual(without_capacity_wait(json.loads((SNAPSHOTS / pred_id / f"{variant}_{tag}.request.json").read_text())),
                                     without_capacity_wait(json.loads((SNAPSHOTS / head_id / f"{variant}_{tag}.request.json").read_text())))

    def test_head_reproduces_the_partial_on_every_shared_point(self):
        for label, (_, partial_id, head_id, refused) in CAMPAIGNS.items():
            with self.subTest(campaign=label):
                partial = {point_key(p): p for p in load(partial_id)["points"]}
                head = {point_key(p): p for p in load(head_id)["points"]}
                self.assertEqual(set(partial) - set(head), set())
                self.assertEqual({k[3] for k in set(head) - set(partial)}, {refused})
                self.assertEqual(len(set(head) - set(partial)), 45)
                self.assertEqual(len(partial), 315)
                for key, old in partial.items():
                    new = head[key]
                    self.assertEqual(new["outcome"], old["outcome"])
                    if label in WAVEFORM_CAMPAIGNS:
                        for field in ("resetn", "por_raw", "physical"):
                            self.assertEqual(new["check"][field], old["check"][field], f"{key}: {field} moved between the partial and the head")
                    else:
                        self.assertEqual((new["error_class"], new["diagnostics"]), (old["error_class"], old["diagnostics"]))

    def test_the_r1000_r500_half_rate_pairs_are_graded_and_consistent(self):
        for label in WAVEFORM_CAMPAIGNS:
            with self.subTest(campaign=label):
                head = load(CAMPAIGNS[label][2])
                pairs = [p for p in head["pairs"] if p["rate_v_per_s"] == 1e3]
                self.assertEqual(len(head["pairs"]), 180)
                self.assertEqual(len(pairs), 45)
                self.assertEqual({p["half_rate_v_per_s"] for p in pairs}, {5e2})
                for pair in pairs:
                    self.assertEqual(pair["por_raw_vdd_grade"], "consistent")
                    self.assertEqual(pair["delay_grade"], "consistent")
                    self.assertTrue(in_band(pair["release_delay_ratio"]))
        # the partial could not grade this pair at all: its r500 segment never ran
        partial = load(CAMPAIGNS["as-drawn"][1])
        ungraded = [p for p in partial["pairs"] if p["rate_v_per_s"] == 1e3]
        self.assertEqual(len(ungraded), 45)
        self.assertEqual({(p["delay_grade"], p["por_raw_vdd_grade"]) for p in ungraded}, {("n/a", "n/a")})


class DiagnosisTieTest(unittest.TestCase):
    def test_the_reassertion_diagnosis_is_tied_to_the_as_drawn_campaign(self):
        old_id, partial_id, head_id = REASSERT
        head = load(head_id)
        self.assertEqual(head["supersedes"], old_id)
        self.assertEqual(head["cites"], REASSERT_SOURCE)
        self.assertEqual(head["links"]["source_record"], f"sim/supply-ramp-top/records/{REASSERT_SOURCE}.md")
        archived = head["archived_netlist"]
        self.assertEqual(archived["snapshot_record"], REASSERT_SOURCE)
        self.assertTrue(archived["spliced_decks_match_frozen_base"])
        self.assertEqual((archived["planned_cases"], archived["decks_prepared"], archived["cases_measured"]), (13, 13, 11))
        self.assertEqual(len(head["cases"]), 13)
        ungraded = {(c["variant"], c["rate"]) for c in head["cases"] if c["check"] is None}
        self.assertEqual(ungraded, REASSERT_UNGRADED)
        self.assertTrue(all(c["job_id"] for c in head["cases"]))  # submitted, not refused
        self.assertEqual(head["verdicts"][REASSERT_POINT]["verdict"], "solver/nonphysical artifact")

        # the diagnosis base deck is the campaign's own r5000 deck, in both the partial and the head
        campaign_deck = sha256(SNAPSHOTS / REASSERT_SOURCE / "as-drawn_r5000.spice")
        self.assertEqual(head["run_meta"]["netlist_snapshot"]["base_sha256"][REASSERT_BASE_CASE], campaign_deck)
        self.assertEqual(sha256(SNAPSHOTS / CAMPAIGNS["as-drawn"][2] / "as-drawn_r5000.spice"), campaign_deck)
        self.assertEqual(head["run_meta"]["case_inputs"][REASSERT_BASE_CASE]["deck_sha256"],
                         sha256(SNAPSHOTS / head_id / f"{REASSERT_BASE_CASE}.spice"))

        # the reproduced point agrees with the campaign to every digit, in the partial and in the head
        base = next(c for c in head["cases"] if c["variant"] == "base" and c["rate"] == 5e3)
        for campaign_id in (REASSERT_SOURCE, CAMPAIGNS["as-drawn"][2]):
            point = campaign_point(load(campaign_id), REASSERT_POINT_KEY)
            self.assertEqual(base["check"]["resetn"]["t_release_s"], point["check"]["resetn"]["t_release_s"])
            self.assertEqual(base["check"]["resetn"]["n_reassert"], 1)
            self.assertEqual(point["check"]["resetn"]["n_reassert"], 1)
            self.assertFalse(point["check"]["physical"]["ok"])
        self.assertEqual(base["check"]["fail_codes"], ["reassert_after_release", "extra_mid_crossings", "nonphysical"])

        # what #706 replaced: the PR #705 diagnosis declared 13 cases, got 2 submissions
        # refused, left 11 unsubmitted, measured nothing and observed no worker stamp
        partial = load(partial_id)
        self.assertEqual(partial["supersedes"], old_id)
        self.assertEqual(len(partial["cases"]), 13)
        self.assertEqual(sum(c["outcome"].startswith("NOT SUBMITTED") for c in partial["cases"]), 11)
        self.assertEqual(sum(c["outcome"].startswith("NO JSON") for c in partial["cases"]), 2)
        self.assertEqual(partial["archived_netlist"], {
            "attempts_evidenced": 2, "cases_measured": 0, "decks_prepared": 4,
            "snapshot": f"sim/supply-ramp-top/netlist-snapshots/{REASSERT_SOURCE}/",
            "snapshot_record": REASSERT_SOURCE, "spliced_decks_match_frozen_base": True})
        self.assertTrue(all("job_id" not in c for c in partial["cases"]))
        self.assertNotIn("fleet_pdk", partial["pdk"])

    def test_the_release_delay_excursion_is_dispositioned_at_the_chain_head(self):
        records = [load(r) for r in RELEASE_DELAY]
        self.assertIsNone(records[0]["supersedes"])
        for newer, older in zip(records[1:], records):
            self.assertEqual(newer["supersedes"], older["record_id"])
        for record in records:
            comparison = record["comparison"]
            self.assertEqual(record["point"], {"id": "fs_-40c_3.30v", "process": "fs", "rate_v_per_s": 5e5, "supply_v": 3.3, "temperature_c": -40})
            self.assertEqual(comparison["band"], list(BAND))
            cross = comparison["cross_record"]
            self.assertEqual(cross["ratio_successor_over_predecessor"], EXCURSION_RATIO)
            self.assertFalse(cross["in_band"])
            self.assertEqual(record["cites"], {"predecessor": CAMPAIGNS["as-drawn"][0], "successor": REASSERT_SOURCE})
            self.assertTrue(record["comparison"]["physical_branch"]["predecessor_inside"])
            self.assertGreater(record["comparison"]["physical_branch"]["n"], 0)
        self.assertEqual(records[0]["attribution"]["verdict"], "runner_toolchain")  # local record, both pins x both engines
        self.assertEqual(records[0]["tools"]["backend"], "local")
        head = records[-1]
        self.assertEqual(head["attribution"]["verdict"], "unresolved")  # fleet head: old pin / ngspice 46 not suppliable
        self.assertEqual(head["tools"]["backend"], "batch")
        self.assertEqual({c["outcome"].split(" ")[0] for c in head["cases"]}, {"NOT", "FAIL", "PASS"})
        self.assertEqual(sum(c["outcome"].startswith("NOT RUN") for c in head["cases"]), 10)

        # the point itself: nonphysical in the predecessor and in both successors, moved by the engine only
        pred_id, partial_id, head_id = CAMPAIGNS["as-drawn"][:3]
        old = campaign_point(load(pred_id), EXCURSION)
        self.assertEqual(old["check"]["release_delay_s"], EXCURSION_OLD_DELAY)
        self.assertFalse(old["check"]["physical"]["ok"])
        self.assertEqual(old["ngspice"], "ngspice-46")
        for new_id in (partial_id, head_id):
            new = campaign_point(load(new_id), EXCURSION)
            self.assertEqual(new["check"]["release_delay_s"], EXCURSION_NEW_DELAY)
            self.assertFalse(new["check"]["physical"]["ok"])
            self.assertEqual(new["ngspice"], "ngspice-47")
        self.assertEqual(EXCURSION_NEW_DELAY / EXCURSION_OLD_DELAY, EXCURSION_RATIO)


class CrossRecordTest(unittest.TestCase):
    def test_nothing_else_moved_outside_the_retained_tolerances_against_the_old_pin(self):
        for label in WAVEFORM_CAMPAIGNS:
            with self.subTest(campaign=label):
                pred_id, _, head_id, _ = CAMPAIGNS[label]
                pred = {point_key(p): p for p in load(pred_id)["points"]}
                head = {point_key(p): p for p in load(head_id)["points"]}
                self.assertEqual(set(pred), set(head))
                self.assertEqual(len(head), 360)
                out_of_band = set()
                vdd_deltas = []
                unreleased = {"old": set(), "new": set()}
                outcome_keys, physicality_keys = set(), set()
                transition_flips = set()
                for key, old in pred.items():
                    new = head[key]
                    old_delay, new_delay = old["check"]["release_delay_s"], new["check"]["release_delay_s"]
                    for side, delay in (("old", old_delay), ("new", new_delay)):
                        if delay is None:
                            unreleased[side].add(key)
                    if old_delay is not None and new_delay is not None and not in_band(new_delay / old_delay):
                        out_of_band.add(key)
                    if old["check"]["por_raw"]["vdd_at_rise_resolved"] and new["check"]["por_raw"]["vdd_at_rise_resolved"]:
                        vdd_deltas.append(abs(new["check"]["por_raw"]["vdd_at_rise_v"] - old["check"]["por_raw"]["vdd_at_rise_v"]))
                    if old["outcome"] != new["outcome"]:
                        outcome_keys.add(key)
                    if old["check"]["physical"]["ok"] != new["check"]["physical"]["ok"]:
                        physicality_keys.add(key)
                    if old["check"]["transition_verdict"] != new["check"]["transition_verdict"]:
                        transition_flips.add((old["check"]["transition_verdict"], new["check"]["transition_verdict"]) + key)
                self.assertEqual(out_of_band, {EXCURSION} if label == "as-drawn" else set())
                # VDD@POR_RAW stays far inside the retained 0.05 V; the maxima are the reported 2.170 / 0.900 mV
                self.assertLess(max(vdd_deltas), 0.05)
                self.assertEqual(round(max(vdd_deltas) * 1e3, 3), MAX_VDD_AT_POR_RAW_DELTA_MV[label])
                self.assertEqual(len(vdd_deltas), 165)
                # 'no_release within window' points, the same ones the transition flips name
                self.assertEqual(unreleased, {
                    "as-drawn": {"old": set(), "new": {("fs", 27, 3.3, 5e5)}},
                    "diag-mn1-l20": {"old": {("sf", -40, 2.97, 5e5)}, "new": {("sf", -40, 2.97, 5e5)}},
                }[label])
                self.assertEqual(transition_flips, TRANSITION_FLIPS[label])
                # every outcome change is the physicality flag moving with the pin, and every transition FAIL is nonphysical
                self.assertEqual(outcome_keys, physicality_keys)
                self.assertEqual(len(outcome_keys), {"as-drawn": 39, "diag-mn1-l20": 34}[label])
                # equal totals do not give the breakdown: join the two sets of point keys.  In the
                # as-drawn campaign four of the 39 outcome changes are also transition-verdict changes;
                # in the diagnostic campaign the four transition changes are on points whose outcome stayed.
                flipped_transition_keys = {f[2:] for f in transition_flips}
                overlap = outcome_keys & flipped_transition_keys
                self.assertEqual((len(outcome_keys - overlap), len(overlap), len(flipped_transition_keys - outcome_keys)),
                                 {"as-drawn": (35, 4, 0), "diag-mn1-l20": (34, 0, 4)}[label])
                if label == "as-drawn":
                    self.assertEqual(overlap, flipped_transition_keys)
                self.assertTrue(all(not head[k]["check"]["physical"]["ok"] for k in head if head[k]["check"]["transition_verdict"] == "FAIL"))
        pred_id, _, head_id, _ = CAMPAIGNS["original-card"]
        for record_id in (pred_id, head_id):
            self.assertEqual({p["outcome"] for p in load(record_id)["points"]}, {"ERROR"})

    def test_half_rate_grades_are_unchanged_except_the_one_named_pair(self):
        changes = {}
        for label in WAVEFORM_CAMPAIGNS:
            pred_id, _, head_id, _ = CAMPAIGNS[label]
            pred = {(p["rate_v_per_s"], p["id"]): p for p in load(pred_id)["pairs"]}
            head = {(p["rate_v_per_s"], p["id"]): p for p in load(head_id)["pairs"]}
            self.assertEqual(set(pred), set(head))
            changes[label] = {(k, pred[k]["delay_grade"], head[k]["delay_grade"]) for k in pred
                              if pred[k]["delay_grade"] != head[k]["delay_grade"]
                              or pred[k]["por_raw_vdd_grade"].split(" ")[0] != head[k]["por_raw_vdd_grade"].split(" ")[0]}
        self.assertEqual(changes["as-drawn"], {((1e6, "fs_27c_3.30v"), "consistent", "n/a (a segment has no release)")})
        self.assertEqual(changes["diag-mn1-l20"], set())
        # which half-rate comparison each campaign recovered between its PR #705 partial and its head
        recovered = {}
        for label in WAVEFORM_CAMPAIGNS:
            partial_pairs = load(CAMPAIGNS[label][1])["pairs"]
            head_pairs = load(CAMPAIGNS[label][2])["pairs"]
            for rate in (1e3, 1e5):
                grades = lambda pairs: {(p["half_rate_v_per_s"], p["delay_grade"], p["por_raw_vdd_grade"].split(" ")[0])
                                        for p in pairs if p["rate_v_per_s"] == rate}
                self.assertEqual(len([p for p in partial_pairs if p["rate_v_per_s"] == rate]), 45)
                recovered[(label, rate)] = (grades(partial_pairs), grades(head_pairs))
        na = lambda half: {(half, "n/a", "n/a")}
        self.assertEqual(recovered[("as-drawn", 1e3)], (na(5e2), {(5e2, "consistent", "consistent")}))
        self.assertEqual(recovered[("as-drawn", 1e5)][0], recovered[("as-drawn", 1e5)][1])  # unchanged
        self.assertEqual(recovered[("diag-mn1-l20", 1e3)][0], recovered[("diag-mn1-l20", 1e3)][1])  # already consistent
        self.assertEqual(recovered[("diag-mn1-l20", 1e3)][1], {(5e2, "consistent", "consistent")})
        self.assertEqual(recovered[("diag-mn1-l20", 1e5)], (na(5e4), {(5e4, "consistent", "censored")}))
        # the one within-record rate-dependent delay pair is the predecessor's own value, unchanged
        for record_id in (CAMPAIGNS["as-drawn"][0], CAMPAIGNS["as-drawn"][2]):
            (pair,) = [p for p in load(record_id)["pairs"] if p["delay_grade"] == "rate-dependent"]
            self.assertEqual((pair["rate_v_per_s"], pair["id"]), (1e6, "ss_27c_3.63v"))
            self.assertAlmostEqual(pair["release_delay_ratio"], 1.7516, places=4)


class EnvelopeTest(unittest.TestCase):
    def test_head_record_links_and_envelopes_resolve(self):
        expected_reports = {CAMPAIGNS[label][2]: 8 for label in CAMPAIGNS}
        expected_reports[REASSERT[2]] = 13
        for record_id, n_reports in expected_reports.items():
            with self.subTest(record=record_id):
                record = load(record_id)
                links = record["links"]
                self.assertEqual(links["record"], f"sim/supply-ramp-top/records/{record_id}.md")
                self.assertEqual(links["json"], f"sim/supply-ramp-top/records/{record_id}.json")
                for path in links.values():
                    self.assertTrue((REPO / path).exists(), path)
                manifest = json.loads((REPO / links["artifact_manifest"]).read_text())
                names = [e["name"] for e in manifest["entries"]]
                self.assertTrue(all(e["uri"].startswith("artifact:") for e in manifest["entries"]))
                reports = [n for n in names if n.endswith("klt-report.json")]
                self.assertEqual(len(reports), n_reports)
                self.assertEqual(len(set(reports)), n_reports)  # one worker report per request / case
                # and they are this record's own: the full path set must equal the one derived from
                # the record id and its request tags (or diagnosis case ids), not merely any eight names
                stage = f"sim/.work/.stage/supply-ramp-top/{record_id}"
                if "requests" in record:
                    self.assertEqual({r["tag"] for r in record["requests"]}, {rate_tag(r) for r in RATES})
                    expected = {f"{stage}/{r['tag']}/klt-report.json" for r in record["requests"]}
                else:
                    expected = {f"{stage}/{c['id']}.klt-report.json" for c in record["cases"]}
                self.assertEqual(set(reports), expected)
        for record_id in RELEASE_DELAY:
            record = load(record_id)
            for path in record["links"].values():
                self.assertTrue((REPO / path).exists(), path)
            self.assertTrue((REPO / record["links"]["frozen_deck"]).exists())
        # the #710 corrections reuse the fleet record's manifest (nothing was re-simulated); the local
        # record has its own.  Each manifest's reports are exactly the cases that ran under that record.
        fleet_id, local_id = RELEASE_DELAY[1], RELEASE_DELAY[0]
        reused = f"manifests/artifacts/supply-ramp-top-{fleet_id}.manifest.json"
        own = f"manifests/artifacts/supply-ramp-top-{local_id}.manifest.json"
        self.assertEqual(load(local_id)["links"]["artifact_manifest"], own)
        for record_id in RELEASE_DELAY[1:]:
            self.assertEqual(load(record_id)["links"]["artifact_manifest"], reused, record_id)
        for source_id, manifest_path in ((fleet_id, reused), (local_id, own)):
            ran = {c["id"] for c in load(source_id)["cases"] if not c["outcome"].startswith("NOT RUN")}
            manifest = json.loads((REPO / manifest_path).read_text())
            reports = {e["name"] for e in manifest["entries"] if e["name"].endswith("klt-report.json")}
            self.assertEqual(reports, {f"sim/.work/.stage/supply-ramp-top/{source_id}/{c}.klt-report.json" for c in ran})


if __name__ == "__main__":
    unittest.main()
