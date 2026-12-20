"""Regression test for variant ownership of the supply-ramp recorder's local probe."""

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_ramp_campaign as campaign


class RecordCrosscheckTest(unittest.TestCase):
    def test_only_probed_variant_records_crosscheck_in_either_order(self):
        probed = "diag-mn1-l20"
        sibling = "as-drawn"
        for order in ((probed, sibling), (sibling, probed)):
            with self.subTest(order=order), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                run = root / "run"
                probe = run / "crosscheck"
                probe.mkdir(parents=True)
                man = campaign.sim_common.load_manifest(campaign.MANIFEST)
                (run / "run.json").write_text(json.dumps({"variants": order, "signature": campaign.run_signature(man)}))
                (probe / "variant.txt").write_text(probed + "\n")
                fixtures = campaign.HERE / "selftest"
                local = {"artifacts": {"waveform": str(fixtures / "single_release.wave.json")}}
                (probe / "report.json").write_text(json.dumps({"corners": [local]}))
                fleet = {
                    "process": "tt",
                    "temperature_c": 27,
                    "supply_v": {"vset": 3.3},
                    "artifacts": {"waveform": str(fixtures / "double_release.wave.json")},
                }
                for variant in order:
                    for r, _ in campaign.all_rates(man):
                        d = run / variant / campaign.rate_tag(r)
                        d.mkdir(parents=True)
                        (d / "netlist.spice").write_text("* deck\n")
                        (d / "request.json").write_text(json.dumps(campaign.build_request("netlist.spice", r, man, "batch", 600)))
                    (run / variant / campaign.rate_tag(1e4) / "report.json").write_text(json.dumps({"corners": [fleet]}))

                pdk = SimpleNamespace(variant="sky130A", installed_commit="test", matches_pin=False)
                tools = {"ngspice": "ngspice-46", "xschem": "test", "python": "test", "platform": "test"}
                with (
                    patch.multiple(campaign, HERE=root, BUILD=root, REPO_ROOT=root),
                    patch.object(campaign.cr, "resolve_pdk", return_value=pdk),
                    patch.object(campaign.sim_common, "host_tool_versions", return_value=tools),
                    patch.multiple(
                        campaign.evidence_store,
                        STAGE_ROOT=root / "stage",
                        MANIFEST_DIR=root / "manifests",
                        preflight_or_exit=Mock(),
                        store_or_exit=Mock(return_value=(root / "manifest.json", root / "summary.md")),
                    ),
                    patch.object(campaign, "datetime") as clock,
                ):
                    # Each variant needs a distinct second for its append-only record ID.
                    clock.now.side_effect = [datetime(2026, 1, 1, 0, 0, s) for s in (0, 1)]
                    self.assertEqual(campaign.main(["record", "--run-id", "run", "--author", "test"]), 0)

                paths = sorted((root / "records").glob("*.json"))
                self.assertEqual(len(paths), 2)
                for variant, path in zip(order, paths):
                    record = json.loads(path.read_text())
                    self.assertEqual(record["variant"]["name"], variant)
                    markdown = path.with_suffix(".md").read_text()
                    comparison = record["crosscheck"]
                    if variant == probed:
                        self.assertEqual(comparison["local"]["verdict"], "PASS")
                        self.assertEqual(comparison["fleet"]["verdict"], "FAIL")
                        self.assertIn(f"variant {probed}", comparison["text"])
                        self.assertIn("## Local cross-check", markdown)
                        self.assertIn(comparison["text"], markdown)
                    else:
                        self.assertIsNone(comparison)
                        self.assertNotIn("## Local cross-check", markdown)


class RefusedCampaignRecordTest(unittest.TestCase):
    def test_a_wholly_refused_campaign_keeps_its_per_rate_refusals_with_null_artifact_links(self):
        man = campaign.sim_common.load_manifest(campaign.MANIFEST)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root / "run"
            (run).mkdir()
            (run / "run.json").write_text(json.dumps({"variants": ["as-drawn"], "signature": campaign.run_signature(man)}))
            for rate, _ in campaign.all_rates(man):
                d = run / "as-drawn" / campaign.rate_tag(rate)
                d.mkdir(parents=True)
                (d / "netlist.spice").write_text("* deck\n")
                (d / "request.json").write_text(json.dumps(campaign.build_request("netlist.spice", rate, man, "batch", 600)))
                (d / "report.json").write_text("")  # klt refused before printing a report
                (d / "klt.stderr").write_text("batch_no_capacity: fleet vCPU budget exhausted")
            pdk = SimpleNamespace(variant="sky130A", installed_commit="test", matches_pin=False)
            tools = {"ngspice": "ngspice-46", "xschem": "test", "python": "test", "platform": "test"}
            store = Mock(side_effect=AssertionError("nothing was staged; the store must not be asked"))
            with (
                patch.multiple(campaign, HERE=root, BUILD=root, REPO_ROOT=root),
                patch.object(campaign.cr, "resolve_pdk", return_value=pdk),
                patch.object(campaign.sim_common, "host_tool_versions", return_value=tools),
                patch.multiple(campaign.evidence_store, STAGE_ROOT=root / "stage", MANIFEST_DIR=root / "manifests",
                               preflight_or_exit=Mock(), store_or_exit=store),
            ):
                self.assertEqual(campaign.main(["record", "--run-id", "run", "--author", "test"]), 0)
            (path,) = (root / "records").glob("*.json")
            record = json.loads(path.read_text())
            self.assertIsNone(record["links"]["artifact_manifest"])
            self.assertIsNone(record["links"]["artifact_summary"])
            self.assertEqual(len(record["requests"]), len(campaign.all_rates(man)))
            self.assertTrue(all("batch_no_capacity" in r["outcome"] for r in record["requests"]))
            store.assert_not_called()


class RefusedReplayRecordTest(unittest.TestCase):
    def test_a_wholly_refused_replay_never_claims_the_fleet_ran_the_decks(self):
        man = campaign.sim_common.load_manifest(campaign.MANIFEST)
        src = "20000101-000000-abcdef12"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root / "run"
            run.mkdir()
            decks = {}
            for rate, _ in campaign.all_rates(man):
                tag = campaign.rate_tag(rate)
                d = run / "as-drawn" / tag
                d.mkdir(parents=True)
                (d / "netlist.spice").write_text("* deck\n")
                (d / "request.json").write_text(json.dumps(campaign.build_request("netlist.spice", rate, man, "batch", 600)))
                (d / "report.json").write_text("")
                (d / "klt.stderr").write_text("batch_no_capacity: fleet vCPU budget exhausted")
                decks[tag] = {"path": f"snap/{tag}.spice", "sha256": campaign.sim_common.file_sha256(d / "netlist.spice"),
                              "xmn1": "XMN1 L=25", "live_build": {"identical": True}}
            (run / "run.json").write_text(json.dumps({
                "variants": ["as-drawn"], "signature": campaign.run_signature(man),
                "netlist_snapshot": {"source_record": src, "snapshot_dir": "snap/", "decks": {"as-drawn": decks}}}))
            pdk = SimpleNamespace(variant="sky130A", installed_commit="test", matches_pin=False)
            tools = {"ngspice": "ngspice-46", "xschem": "test", "python": "test", "platform": "test"}
            with (
                patch.multiple(campaign, HERE=root, BUILD=root, REPO_ROOT=root),
                patch.object(campaign.cr, "resolve_pdk", return_value=pdk),
                patch.object(campaign.sim_common, "host_tool_versions", return_value=tools),
                patch.multiple(campaign.evidence_store, STAGE_ROOT=root / "stage", MANIFEST_DIR=root / "manifests",
                               preflight_or_exit=Mock(), store_or_exit=Mock()),
            ):
                self.assertEqual(campaign.main(["record", "--run-id", "run", "--supersedes", src, "--author", "test"]), 0)
            (path,) = (root / "records").glob("*.json")
            record = json.loads(path.read_text())
            markdown = path.with_suffix(".md").read_text()
            self.assertEqual(campaign.reports_returned(record["requests"])[0], 0)
            self.assertEqual(record["matrix"]["n_points_with_waveform"], 0)
            for text in (record["tools"]["xschem_note"], markdown):
                self.assertNotIn("it executed the archived", text)
                self.assertNotIn("Deck actually run", text)
                self.assertNotIn("actually run carries", text)
            self.assertIn("unconfirmed", record["tools"]["xschem_note"])
            self.assertIn("no request returned a report", markdown)
            self.assertIn("Deck submitted** (0 of 8", markdown)
            # a run that executed nothing must not claim the grid ran on the fleet
            for text in (record["tools"]["ngspice"], markdown):
                self.assertNotIn("the grid ran on the fleet", text)
            self.assertEqual(record["tools"]["ngspice"].split(" (host;")[0], "ngspice-46")
            # declared / returned-with-ERROR / no-result are distinct counts (360 declared, none returned)
            m = record["matrix"]
            self.assertEqual((m["n_points"], m["n_points_returned"], m["n_points_error"], m["n_points_no_result"]), (360, 0, 0, 360))
            self.assertEqual(len(record["points"]), 0)
            self.assertIn("360 point(s) declared; 0 returned a corner result", markdown)
            self.assertIn("360 have no returned result", markdown)
            self.assertNotIn("reported as ERROR below", markdown)


if __name__ == "__main__":
    unittest.main()
