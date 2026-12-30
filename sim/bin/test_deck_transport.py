#!/usr/bin/env python3
"""Deck-transport tests for the two fleet-submitting bespoke runners (issue #319).

Stdlib only, no SPICE, no PDK, no fleet -- but by two different mechanisms, and the
difference matters.  The request-construction classes get a `klt` stub, prepended to
`PATH` by their own `setUp`, answering `--version` and `sim` the way the real verb's
outputs are shaped, so request construction, the shipped-`.spiceinit` path,
report-to-result mapping and the no-local-fallback failure path are all exercised without
a batch job.  The per-runner CLI probes in the last class get **no** replaying stub
either: they spawn real runners against a *tripwire* `klt` that records and refuses
every verb -- `sim`, the one that can submit a campaign, included -- so no probe can
execute the real tool at all.  `cli()` asserts the tripwire stayed silent after every
probe, so an argv a runner *accepts* fails the suite instead of submitting (see that
class's docstring, PR #359, and issue #363).

The last two classes widen that scope from the request to the CLI that feeds it, across
every `sim/*/run_*.py` rather than only the two bespoke ones: `batch.capacity_wait_s` is
one field with one declaration now, and the source guards plus per-runner subprocess
probes there are what keep a twelfth hand-rolled copy of its flag from being written
(issue #339).

In between, the build loop itself: the three bespoke runners each carried the same
points -> `decks[]` + files -> `deck_request(...)` loop until issue #641 moved it into
`sim_common.deck_request_from_points()`.  `request.json` is recorded evidence with a
contractual key order, so those tests pin the shared helper to the serialisation of the
former per-driver copies and refuse a fourth hand-rolled one.

Modelled on sim/bin/test_corner_run_batch.py.

Run: python3 -I sim/bin/test_deck_transport.py
 or: python3 -m pytest sim/bin/
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path
from typing import ClassVar

BIN = Path(__file__).resolve().parent
REPO = BIN.parent.parent
sys.path.insert(0, str(BIN))

import sim_common  # noqa: E402
from klt_fixture import (FixtureSelectionTests, SharedHelperDefinitionsTests,  # noqa: E402
                         klt_first, load, make_pdk)

# The stub writes its argv to STUB_KLT_LOG and replays a canned report, so a test can
# assert BOTH what was submitted (one request, never one per point) and what came back.
STUB_KLT = BIN / "fixtures" / "deck-submit" / "klt"

# The per-runner probe class runs its subprocesses behind this *tripwire* `klt` instead
# of the real tool.  The only verb that can submit a campaign (`sim`) is recorded in
# TRIPWIRE_LOG and refused, so a probe argv argparse accepts cannot reach the fleet --
# no matter its shape, option types, option positions, or whether the runner parses
# with parse_args or parse_known_args (issue #363).  `--version` is answered the way
# STUB_KLT does, and every other verb is refused too, never delegated: measured across
# all CAPACITY_WAIT_RUNNERS, no probe invokes `klt` at all -- `--help` exits rc 0
# and an argv argparse rejects exits rc 2, both inside argparse, and the runners'
# capability gate (`klt artifact put --help`, via evidence_store.preflight_or_exit)
# runs inside the subcommand handlers, which no probe ever reaches.  Refusing every
# verb keeps the containment absolute: no probe can execute the real, credentialed
# `klt` on this host.
TRIPWIRE_KLT = BIN / "fixtures" / "deck-tripwire" / "klt"

# The stand-in for the real tool that the non-delegation test puts behind the
# tripwire on PATH: `delegated <argv>` on stdout is the signal that it was reached.
BEHIND_KLT = BIN / "fixtures" / "deck-tripwire-behind" / "klt"


OP = load(REPO / "sim" / "bias-core-op-branch" / "run_op_branch.py", "run_op_branch_mod")
PNP = load(REPO / "sim" / "pnp-mismatch" / "run_pnp_mismatch.py", "run_pnp_mismatch_mod")
EA = load(REPO / "sim" / "por-bias-ok-early-assert" / "run_early_assert.py", "run_early_assert_mod")


def op_args(**kw) -> argparse.Namespace:
    return argparse.Namespace(timeout=600, max_workers=8, wait_for_capacity=600, **kw)


# ---------------------------------------------------------------------------
# request construction
# ---------------------------------------------------------------------------


class DeckRequestShape(unittest.TestCase):
    def test_deck_request_declares_no_corner_fields(self):
        req = sim_common.deck_request([{"id": "u", "deck": "u/deck.spice"}], "batch", timeout_s=42,
                                      capacity_wait_s=600, max_workers=8)
        # klt rejects a document declaring both shapes by name, so the two must not mix.
        for forbidden in ("netlist", "corners", "analysis", "measurements", "monte_carlo"):
            self.assertNotIn(forbidden, req)
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(req["models"], {"pdk": "sky130A"})
        self.assertEqual(req["options"], {"timeout_s": 42, "max_workers": 8})
        self.assertEqual(req["batch"], {"runner_version_check": "warn", "capacity_wait_s": 600})

    def test_local_backend_carries_no_batch_block(self):
        req = sim_common.deck_request([{"id": "u", "deck": "u/deck.spice"}], "local", timeout_s=42)
        self.assertNotIn("batch", req)

    def test_model_lib_is_spelled_for_the_runner_not_this_host(self):
        # A shipped deck is never rewritten: an absolute path under the SUBMITTING host's
        # own PDK root is refused by klt rather than retargeted at the runner's.
        self.assertEqual(sim_common.runner_lib_ref(),
                         "$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice")


class OpBranchRequest(unittest.TestCase):
    def setUp(self):
        self.points = OP.build_points(quick=True)
        self.body = ["* body", "R1 VDD 0 1k"]
        self.req, self.files = OP.build_request(self.points, self.body, make_pdk(), "batch", op_args())

    def test_one_request_covers_every_point(self):
        self.assertEqual(len(self.req["decks"]), len(self.points))
        self.assertEqual([u["id"] for u in self.req["decks"]], [p.point_id for p in self.points])

    def test_every_unit_ships_its_own_spiceinit_as_an_input(self):
        for unit in self.req["decks"]:
            self.assertEqual(unit["inputs"], [{"path": f"units/{unit['id']}/spiceinit",
                                               "name": ".spiceinit"}])
            self.assertIn(unit["inputs"][0]["path"], self.files)
            self.assertIn(unit["deck"], self.files)

    def test_sparse_variant_disables_klu_in_its_shipped_spiceinit(self):
        # The one setting that cannot travel any other way: the fleet runner ignores
        # options.ngspice_init, and `klu` is not in klt's ngspice_options allow-list.
        sparse = self.files["units/sweep-sparse_tt_27c_2.97v/spiceinit"]
        klu = self.files["units/sweep-klu_tt_27c_2.97v/spiceinit"]
        self.assertIn("* option klu", sparse)
        self.assertIn("DISABLED by", sparse)
        self.assertNotIn("\n* option klu", klu)
        self.assertIn("option klu", klu)

    def test_variant_options_and_nodeset_reach_the_deck(self):
        srcstep = self.files["units/variant-srcstep_tt_27c_2.97v/deck.spice"]
        nodeset = self.files["units/variant-nodeset_tt_27c_2.97v/deck.spice"]
        self.assertIn(".option gminsteps=0", srcstep)
        self.assertIn(".nodeset v(vref)=1.25", nodeset)
        self.assertNotIn(".nodeset", srcstep)

    def test_deck_names_the_runner_resolved_library(self):
        deck = self.files["units/sweep-klu_tt_27c_2.97v/deck.spice"]
        self.assertIn('.lib "$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice" tt', deck)
        self.assertNotIn("/nonexistent/pdk-root", deck)

    def test_the_three_determinism_repeats_are_byte_identical_decks(self):
        # A corner grid cannot express "run this identical point three times"; the deck
        # list can, and the control check depends on the decks really being identical.
        decks = {self.files[f"units/control-repeat{i}_tt_27c_2.97v/deck.spice"] for i in (1, 2, 3)}
        self.assertEqual(len(decks), 3)  # they differ only in the `* point:` comment
        bodies = {"\n".join(ln for ln in d.splitlines() if not ln.startswith("* point:"))
                  for d in decks}
        self.assertEqual(len(bodies), 1)


class PnpRequest(unittest.TestCase):
    def setUp(self):
        self.points = PNP.build_points(20)
        args = argparse.Namespace(timeout=3600, max_workers=6, wait_for_capacity=600)
        self.req, self.files = PNP.build_request(self.points, make_pdk(), "batch", args)

    def test_one_request_covers_all_six_points(self):
        self.assertEqual(len(self.req["decks"]), 6)
        self.assertEqual([u["id"] for u in self.req["decks"]], [p.corner_id for p in self.points])

    def test_testbench_is_shipped_byte_for_byte(self):
        # Method preservation (issue #319 risk item 2): the in-deck `.control` Monte
        # Carlo loop is the sampling method the existing record was minted by, so the
        # deck must cross to the fleet unmodified rather than become a monte_carlo block.
        shipped = self.files["units/tt_mm_27c_nosupply/tb_pnp_mismatch.spice"]
        self.assertEqual(shipped, PNP.DECK.read_text())
        self.assertIn("dowhile run < nruns", shipped)
        self.assertNotIn("monte_carlo", json.dumps(self.req))

    def test_seed_and_sample_count_ride_in_the_shipped_spiceinit(self):
        a = self.files["units/tt_mm_27c_nosupply/spiceinit"]
        b = self.files["units/tt_mm_27c_nosupply_seed-b/spiceinit"]
        self.assertIn("set mc_seed=20260825", a)
        self.assertIn("set mc_runs=20", a)
        self.assertIn("set mc_seed=20260826", b)
        # ...and the deck reads exactly those two variable names.
        self.assertIn("$?mc_seed", PNP.DECK.read_text())
        self.assertIn("$?mc_runs", PNP.DECK.read_text())

    def test_each_section_gets_its_own_corner_shim(self):
        sections = {u: self.files[f"units/{u}/corner.spice"] for u in
                    ("tt_mm_27c_nosupply", "tt_27c_nosupply_mm-off", "mc_27c_nosupply")}
        self.assertIn('" tt_mm\n', sections["tt_mm_27c_nosupply"])
        self.assertIn('" tt\n', sections["tt_27c_nosupply_mm-off"])
        self.assertIn('" mc\n', sections["mc_27c_nosupply"])
        for text in sections.values():
            self.assertIn("$PDK_ROOT/sky130A/", text)
            self.assertNotIn("/nonexistent/pdk-root", text)


class EarlyAssertRequest(unittest.TestCase):
    """The third deck-transport runner, whose `deck_unit` differs for real: it declares
    the `outputs` klt must bring back.  The shared build loop must leave that alone."""

    def setUp(self):
        man = json.loads(EA.MANIFEST.read_text())
        self.points = EA.build_points("pilot", man)[:4]
        self.args = argparse.Namespace(timeout=900, max_workers=8, wait_for_capacity=600)
        self.req, self.files = EA.build_request(self.points, {d: "* body" for d in EA.OFFSETS},
                                                make_pdk(), "batch", self.args)

    def test_one_request_covers_every_point_with_its_wave_output(self):
        self.assertEqual([u["id"] for u in self.req["decks"]], [p.point_id for p in self.points])
        for unit in self.req["decks"]:
            self.assertEqual(unit["outputs"], [EA.WAVE])
            self.assertEqual(unit["timeout_s"], 900)
            self.assertIn(unit["deck"], self.files)
            self.assertIn(unit["inputs"][0]["path"], self.files)
        self.assertEqual(self.req["options"], {"timeout_s": 900, "max_workers": 8})
        self.assertEqual(self.req["batch"], {"runner_version_check": "warn", "capacity_wait_s": 600})


# ---------------------------------------------------------------------------
# the build loop: one copy (issue #641)
# ---------------------------------------------------------------------------

# op-branch, pnp-mismatch and early-assert each carried the same loop -- points to
# `decks[]` entries, files merged in point order, then one `deck_request(...)` call with
# the same argument expression -- and each repeat of it had to be edited in lockstep
# (`max_workers`, then `capacity_wait_s`).  `sim_common.deck_request_from_points()` is
# now that loop, once.  `request.json` is recorded evidence whose key order is
# contractual, so the helper is pinned here to the serialisation of the former copies,
# and a fourth hand-rolled copy fails the source guard instead of landing.


class DeckRequestFromPoints(unittest.TestCase):
    """The oracle is the pre-#641 per-driver `build_request`, argument for argument,
    including the `if backend == "batch"` guard on the capacity wait that
    `deck_request()` already applies itself and the helper therefore drops."""

    POINTS: ClassVar[tuple[str, ...]] = ("a", "b", "c")
    ARGSETS: ClassVar[dict[str, argparse.Namespace]] = {
        "the drivers' defaults": argparse.Namespace(timeout=600, max_workers=8, wait_for_capacity=600.0),
        "no max_workers": argparse.Namespace(timeout=3600, max_workers=None, wait_for_capacity=600.0),
        "a zero wait": argparse.Namespace(timeout=900, max_workers=8, wait_for_capacity=0.0),
        "a fractional wait": argparse.Namespace(timeout=600, max_workers=4, wait_for_capacity=0.5),
    }

    @staticmethod
    def unit(point: str, timeout: int) -> dict:
        return {"id": point, "deck": f"units/{point}/deck.spice",
                "inputs": [{"path": f"units/{point}/spiceinit", "name": ".spiceinit"}],
                "timeout_s": timeout}

    def former_copy(self, backend: str, args) -> tuple[dict, dict[str, str]]:
        units, files = [], {}
        for point in self.POINTS:
            units.append(self.unit(point, args.timeout))
            files[f"units/{point}/deck.spice"] = f"* {point}"
        request = sim_common.deck_request(
            units, backend, timeout_s=args.timeout, pdk_variant="sky130A",
            capacity_wait_s=args.wait_for_capacity if backend == "batch" else 0,
            max_workers=args.max_workers)
        return request, files

    def shared(self, backend: str, args) -> tuple[dict, dict[str, str]]:
        def unit_fn(point, timeout):
            return self.unit(point, timeout), {f"units/{point}/deck.spice": f"* {point}"}

        return sim_common.deck_request_from_points(self.POINTS, unit_fn, backend, make_pdk(), args)

    def test_serialises_exactly_as_the_former_per_driver_copies(self):
        for backend in ("batch", "local"):
            for label, args in self.ARGSETS.items():
                with self.subTest(f"{backend}: {label}"):
                    former, former_files = self.former_copy(backend, args)
                    shared, shared_files = self.shared(backend, args)
                    self.assertEqual(json.dumps(shared), json.dumps(former))
                    self.assertEqual(shared, former)
                    self.assertEqual(list(shared_files), list(former_files))
                    self.assertEqual(shared_files, former_files)

    def test_a_batch_wait_reaches_the_request_and_a_local_one_leaves_no_batch_block(self):
        """The dropped conditional, stated as behaviour rather than as equality with the
        old code: the same `args` give `capacity_wait_s` on batch and nothing on local."""
        args = self.ARGSETS["the drivers' defaults"]
        self.assertEqual(self.shared("batch", args)[0]["batch"],
                         {"runner_version_check": "warn", "capacity_wait_s": 600.0})
        self.assertNotIn("batch", self.shared("local", args)[0])

    def test_units_keep_point_order_and_take_the_timeout_from_args(self):
        request, files = self.shared("batch", self.ARGSETS["a zero wait"])
        self.assertEqual([u["id"] for u in request["decks"]], list(self.POINTS))
        self.assertEqual({u["timeout_s"] for u in request["decks"]}, {900})
        self.assertEqual(list(files), [f"units/{p}/deck.spice" for p in self.POINTS])
        self.assertNotIn("capacity_wait_s", request["batch"])

    def test_an_empty_point_list_gives_an_empty_deck_list_and_no_files(self):
        args = self.ARGSETS["the drivers' defaults"]
        request, files = sim_common.deck_request_from_points(
            [], lambda point, timeout: self.fail(f"unit_fn called for {point!r}"),
            "local", make_pdk(), args)
        self.assertEqual((request["decks"], files), ([], {}))
        self.assertNotIn("batch", request)


class BuildLoopIsDeclaredOnce(unittest.TestCase):
    def test_no_runner_calls_deck_request_itself(self):
        """The guard against a fourth copy: a `decks[]` runner hands its points to
        `deck_request_from_points()`; the loop around `deck_request()` lives there only."""
        offenders = [f"{rel}:{n}: {line.strip()}"
                     for rel, src in runner_sources().items()
                     for n, line in enumerate(src.splitlines(), start=1)
                     if re.search(r"(?<![A-Za-z_])deck_request\(", line)]
        self.assertEqual(offenders, [],
                         "a runner calls sim_common.deck_request() itself instead of "
                         "sim_common.deck_request_from_points():\n  " + "\n  ".join(offenders))

    def test_every_runner_using_the_shared_loop_is_loaded_here(self):
        """A fourth deck-transport runner joins this file's loaded runners or fails here,
        so its own `deck_unit` differences get the coverage the first three have."""
        using = {rel for rel, src in runner_sources().items() if "deck_request_from_points(" in src}
        loaded = {Path(m.__file__).resolve().relative_to(REPO / "sim").as_posix() for m in (OP, PNP, EA)}
        self.assertEqual(using, loaded,
                         "a runner builds its request through deck_request_from_points() but is "
                         "not loaded in this file, or vice versa:\n  "
                         + "\n  ".join(sorted(using ^ loaded)))


# ---------------------------------------------------------------------------
# report mapping
# ---------------------------------------------------------------------------


class ReportMapping(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-report-"))
        (self.tmp / "u1").mkdir()
        (self.tmp / "u1" / "stdout.bin").write_bytes(b"vref = 1.25\n\xff bad utf8\nngspice-47 done\n")
        (self.tmp / "u1" / "stderr.bin").write_bytes(b"warn\n")
        self.report = {"outdir": str(self.tmp), "units": [
            {"id": "u1", "status": "pass", "exit_code": 0, "timed_out": False,
             "stdout": "u1/stdout.bin", "stderr": "u1/stderr.bin"}]}

    def test_streams_are_concatenated_and_decoded_leniently(self):
        unit = sim_common.deck_units(self.report)["u1"]
        raw = sim_common.deck_streams(self.report, unit)
        self.assertIn("vref = 1.25", raw)
        self.assertTrue(raw.endswith("warn\n"))  # stdout then stderr, as the local path read them
        self.assertEqual(sim_common.fleet_ngspice(raw), "ngspice-47")

    def test_deck_units_is_empty_for_a_non_deck_report(self):
        self.assertEqual(sim_common.deck_units({"corners": []}), {})
        self.assertEqual(sim_common.deck_units(None), {})

    def test_missing_unit_fails_the_point_instead_of_dropping_it(self):
        point = OP.build_points(quick=True)[0]
        res = OP.result_from_unit(point, "* deck", self.report, None)
        self.assertEqual(res["rc"], -1)
        self.assertIn("no unit in the klt deck report", res["raw"])
        self.assertFalse(OP.evaluate(res)["pass"])

    def test_log_solver_reads_the_engine_banner(self):
        self.assertEqual(sim_common.log_solver("Using KLU as Direct Linear Solver"), "KLU")
        self.assertEqual(sim_common.log_solver("Using SPARSE 1.3 as Direct Linear Solver"), "SPARSE 1.3")
        self.assertIsNone(sim_common.log_solver("no banner here"))


class SolverCrossCheck(unittest.TestCase):
    """`solver_variant_reached[...]` is what makes a silently-dropped `.spiceinit`
    setting fail the record instead of being recorded as a variant nobody ran."""

    def results(self, klu_solver, sparse_solver):
        out = []
        for variant, solver in (("klu", klu_solver), ("sparse", sparse_solver)):
            for supply in (2.97, 3.63):
                out.append({"point_id": f"sweep-{variant}_tt_27c_{supply:.2f}v", "role": "sweep",
                            "variant": variant, "supply_v": supply, "temperature_c": 27.0,
                            "branch": "good", "vref": 1.25, "isup": 1e-6, "solver": solver,
                            "checks": [], "pass": True})
        return out

    def check(self, results, name):
        return next(c for c in OP.cross_checks(results) if c["name"] == name)

    def test_passes_when_each_variant_ran_under_its_declared_solver(self):
        good = self.results("KLU", "SPARSE 1.3")
        self.assertTrue(self.check(good, "solver_variant_reached[klu]")["pass"])
        self.assertTrue(self.check(good, "solver_variant_reached[sparse]")["pass"])

    def test_fails_when_the_sparse_variant_silently_ran_under_klu(self):
        # i.e. the shipped .spiceinit was dropped: both variants are then the SAME run,
        # and `solver_dependence` below would be comparing a variant against itself.
        bad = self.results("KLU", "KLU")
        self.assertFalse(self.check(bad, "solver_variant_reached[sparse]")["pass"])
        self.assertTrue(self.check(bad, "solver_variant_reached[klu]")["pass"])

    def test_fails_when_no_solver_was_announced_at_all(self):
        self.assertFalse(self.check(self.results(None, None), "solver_variant_reached[klu]")["pass"])


# ---------------------------------------------------------------------------
# submit, with a stubbed klt
# ---------------------------------------------------------------------------


class SubmitWithStubbedKlt(unittest.TestCase):
    def setUp(self):
        path = klt_first(STUB_KLT, os.environ["PATH"])
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-submit-"))
        self.log = self.tmp / "klt.log"
        self.saved_env = dict(os.environ)
        os.environ["PATH"] = path
        os.environ["STUB_KLT_LOG"] = str(self.log)
        os.environ["STUB_KLT_STDOUT"] = (
            "Using @SOLVER@ as Direct Linear Solver\nvref = 1.25\n-i(v1) = 1e-06\nngspice-47 done\n"
        )
        os.environ.pop("STUB_KLT_FAIL", None)
        self.points = OP.build_points(quick=True)
        self.req, self.files = OP.build_request(self.points, ["* body"], make_pdk(), "batch", op_args())

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)

    def submit(self):
        d = self.tmp / "run" / "batch"
        return d, sim_common.submit_prepared(
            d, None, self.req, "msg", "label", files=self.files)

    def test_one_submit_for_the_whole_grid_not_one_per_point(self):
        d, outcome = self.submit()
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.assertEqual(outcome["exit"], 0)
        self.assertFalse((d / "netlist.spice").exists())  # a deck request has no netlist
        self.assertTrue((d / "request.json").is_file())
        for unit in self.req["decks"]:
            self.assertTrue((d / unit["deck"]).is_file())
            self.assertTrue((d / unit["inputs"][0]["path"]).is_file())

    def test_shipped_spiceinit_reaches_the_engine_per_variant(self):
        # The stub reports the solver its unit's own .spiceinit selected, so this asserts
        # the end-to-end path the real fleet run demonstrates: request -> staged input ->
        # engine -> log -> record check.
        d, _ = self.submit()
        report = json.loads((d / "report.json").read_text())
        units = sim_common.deck_units(report)
        results = [OP.evaluate(OP.result_from_unit(p, "", report, units.get(p.point_id)))
                   for p in self.points]
        by_variant = {}
        for r in results:
            by_variant.setdefault(r["variant"], set()).add(r["solver"])
        self.assertEqual(by_variant["klu"], {"KLU"})
        self.assertEqual(by_variant["sparse"], {"SPARSE 1.3"})
        for name in ("solver_variant_reached[klu]", "solver_variant_reached[sparse]"):
            self.assertTrue(next(c for c in OP.cross_checks(results) if c["name"] == name)["pass"])

    def test_refusal_is_recorded_verbatim_and_never_retried_locally(self):
        os.environ["STUB_KLT_FAIL"] = "1"
        d, outcome = self.submit()
        self.assertNotEqual(outcome["exit"], 0)
        self.assertEqual(sim_common.deck_units(json.loads((d / "report.json").read_text() or "{}")), {})
        self.assertIn("batch_no_capacity", (d / "klt.stderr").read_text())
        self.assertEqual(len(self.log.read_text().splitlines()), 1)  # no second path tried

    def test_the_positional_timeout_flag_keeps_its_slot(self):
        """`return_client_timeout` is the eighth positional argument, as before the callbacks existed; the callbacks are keyword-only."""
        import subprocess
        from unittest import mock
        d = self.tmp / "run" / "positional"
        with mock.patch.object(sim_common.subprocess, "run", side_effect=subprocess.TimeoutExpired("klt", 1)) as run:
            out = sim_common.submit_prepared(d, "* n\n", {"netlist": "n.spice"}, "m", "l", None, False, True)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(out["status"], "CLIENT-TIMEOUT")

    def test_receipt_ownership_reads_the_receipt_the_way_launch_receipt_does(self):
        """A receipt with a client notice before the JSON still names its job; a different job id does not own it."""
        d = self.tmp / "run" / "owner"
        d.mkdir(parents=True)
        (d / "job.json").write_text('notice: submitted\n{"status":"submitted","job_id":"klt-sim-1"}\n')
        self.assertEqual(sim_common.launch_receipt(d)["job_id"], "klt-sim-1")
        self.assertTrue(sim_common.holds_receipt_of(d, "klt-sim-1"))
        self.assertFalse(sim_common.holds_receipt_of(d, "klt-sim-2"))
        self.assertFalse(sim_common.holds_receipt_of(self.tmp / "run" / "none", "klt-sim-1"))

    def test_a_receipt_write_failure_is_raised_unless_the_caller_keeps_the_answer(self):
        real = Path.write_text
        def failing(self, *a, **k):
            if self.name.removesuffix(".tmp") == "report.json":  # `_write_atomic` writes `<name>.tmp` then renames
                raise OSError(28, "No space left on device")
            return real(self, *a, **k)
        with unittest.mock.patch.object(Path, "write_text", failing), self.assertRaises(OSError):
            self.submit()
        with unittest.mock.patch.object(Path, "write_text", failing):
            res = sim_common.submit_prepared(self.tmp / "run" / "kept", None, self.req, "msg", "label", files=self.files,
                                             keep_answer_on_write_error=True)
        self.assertEqual(res["exit"], 0)
        self.assertEqual(len(res["write_errors"]), 1)

    def test_pnp_submit_is_also_one_request(self):
        points = PNP.build_points(5)
        args = argparse.Namespace(timeout=3600, max_workers=6, wait_for_capacity=600)
        req, files = PNP.build_request(points, make_pdk(), "batch", args)
        d = self.tmp / "pnp" / "batch"
        sim_common.submit_prepared(d, None, req, "msg", "label", files=files)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        report = json.loads((d / "report.json").read_text())
        self.assertEqual(len(sim_common.deck_units(report)), 6)


# ---------------------------------------------------------------------------
# the capacity-wait flag: one declaration, every runner (issue #339)
# ---------------------------------------------------------------------------

# `batch.capacity_wait_s` is written in exactly two places -- `sim_common.base_request()`
# and `sim_common.deck_request()` -- so it is ONE knob.  It was declared eleven times, by
# hand, under two flag names (`--wait-for-capacity` on five runners, `--capacity-wait` on
# six) with two defaults (600 on two, 0 on nine) and two types (float on ten, int on one).
# An operator who typed the spelling the fleet host rule mandates got `unrecognized
# arguments` on six of the eleven; the nine that defaulted it to 0 failed a submit on a
# Spot capacity refusal instead of waiting it out, which is how
# `sim/temp-core-startup-solver/records/20261010-100955-292949a.md:32` came to record
# `NOT-RUN: fleet refused (batch_no_capacity)`.
#
# Issue #339 replaced all eleven with `sim_common.add_capacity_wait_arg()`.  This section
# is the cross-runner contract that keeps a TWELFTH copy from being written: the source
# guards below fail on any local re-declaration, and the subprocess probes assert the one
# name actually reaches every runner's own parser rather than only sim_common's.

# runner (relative to sim/) -> the argv prefix that parses a submit.  The bespoke
# runners parse at top level and reach the flag through `add_common_args()`; the
# campaign runners parse their submit on a `run` subparser and call the helper on it.
CAPACITY_WAIT_RUNNERS = {
    "bias-core-op-branch/run_op_branch.py": [],
    "pnp-mismatch/run_pnp_mismatch.py": [],
    "por-bias-ok-early-assert/run_early_assert.py": [],
    "brownout-top/run_brownout_campaign.py": ["run"],
    "glitch-top/run_glitch_campaign.py": ["run"],
    "glitch-top/run_glitch_solver.py": ["run"],
    "glitch-top/run_glitch_unresolved.py": ["run", "--stage", "pilot"],
    "iq-top/run_iq_campaign.py": ["run"],
    "iq-top/run_iq_sensitivity.py": ["run"],
    "por-comparator-thresholds/run_thresholds_campaign.py": ["run"],
    "supply-ramp-top/run_ramp_campaign.py": ["run"],
    "supply-ramp-top/run_reassert_diagnosis.py": ["run"],
    "temp-core-accuracy-mc/run_accuracy_mc.py": ["run"],
    "temp-core-chop-offset/run_chop_offset.py": ["run"],
    "temp-core-pad-load/run_pad_load.py": [],
    "temp-core-startup-solver/run_solver_sweep.py": ["run"],
}

CANONICAL_FLAG = "--wait-for-capacity"
DEPRECATED_ALIAS = "--capacity-wait"

# Tokens argparse rejects *in the positions today's probes place them*: `--help` exits 0
# inside argparse, and each of the other two makes `parse_args()` exit 2 there.  On its
# own the set promises nothing about position or option type -- as the value of a bare
# string option (`--run-id`, `--author`) `not-a-number` parses fine on every runner and
# would submit -- so this is only a cheap pre-check that fails inside the test process,
# before any subprocess.  The actual guarantee is the tripwire `klt` every probe runs
# behind, plus the expected argparse outcome each probe must declare (see the probe
# class below).
NOT_A_NUMBER = "not-a-number"              # rejected by `type=float`
UNRECOGNISED_PROBE = "--loom-339-unrecognised-probe"   # rejected as a leftover option
SUBMIT_FREE_TOKENS = frozenset({"--help", NOT_A_NUMBER, UNRECOGNISED_PROBE})


def parser_declarations_of(src: str, flags: tuple[str, ...]) -> list[tuple[int, str]]:
    """(line, flag) for every `<parser>.add_argument(...)` in `src` that declares one of
    `flags`, however the call is wrapped across lines.

    A runner that merely FORWARDS the flag to another tool (`["klt", "sim", ...,
    "--wait-for-capacity", n]`) is not a declaration: only an `add_argument` /
    `add_option` call naming the flag as one of its option strings is."""
    found = []
    for node in ast.walk(ast.parse(src)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("add_argument", "add_option")):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and arg.value in flags:
                    found.append((node.lineno, arg.value))
    return sorted(found)


def runner_sources() -> dict[str, str]:
    """`{path relative to sim/: source}` for every `sim/*/run_*.py`."""
    found = {p.relative_to(REPO / "sim").as_posix(): p.read_text()
             for p in sorted((REPO / "sim").glob("*/run_*.py"))}
    assert found, "no runner sources found"
    return found


class CapacityWaitFlagIsDeclaredOnce(unittest.TestCase):
    """The declaration lives in sim_common and nowhere else."""

    def test_the_helper_defaults_to_the_host_rule_value(self):
        p = argparse.ArgumentParser()
        sim_common.add_capacity_wait_arg(p)
        self.assertEqual(p.parse_args([]).wait_for_capacity, 600.0)
        self.assertEqual(sim_common.CAPACITY_WAIT_DEFAULT, 600.0)

    def test_both_spellings_land_on_the_same_field(self):
        p = argparse.ArgumentParser()
        sim_common.add_capacity_wait_arg(p)
        for argv in ([CANONICAL_FLAG, "120"], [DEPRECATED_ALIAS, "120"]):
            with self.subTest(argv[0]):
                self.assertEqual(p.parse_args(argv).wait_for_capacity, 120.0)

    def test_the_canonical_flag_owns_the_default_whatever_the_alias_carries(self):
        """What this proves: the default an operator gets is the one the CALLER passed,
        not something the alias contributes -- argparse seeds a shared `dest` from the
        FIRST action declaring it.

        What it deliberately does not claim: this is not a guard on the alias's
        `default=SUPPRESS`.  Measured on PR #359 (Python 3.12), the alias's default is
        unobservable in every configuration `add_capacity_wait_arg` can produce -- a real
        `default=0.0` there changes nothing, both on one parser (the canonical action is
        first and wins) and across a parent parser plus a subparser (the subparser's own
        canonical default wins the copy-back).  `SUPPRESS` is kept because it states the
        intent and cannot be the thing that decides a submit, but it is defence in depth,
        not behaviour under test; the two live guards on this flag's default are
        `test_the_helper_defaults_to_the_host_rule_value` and
        `test_the_default_reaches_the_request_as_the_host_rule_value`."""
        p = argparse.ArgumentParser()
        sim_common.add_capacity_wait_arg(p, default=42)
        self.assertEqual(p.parse_args([]).wait_for_capacity, 42.0)
        self.assertEqual(p.parse_args([DEPRECATED_ALIAS, "5"]).wait_for_capacity, 5.0)

    def test_help_teaches_exactly_one_name(self):
        p = argparse.ArgumentParser(prog="x")
        sim_common.add_capacity_wait_arg(p)
        text = p.format_help()
        self.assertIn(CANONICAL_FLAG, text)
        self.assertNotIn(DEPRECATED_ALIAS, text)

    def test_zero_still_omits_the_field_from_the_request(self):
        """The pre-#339 fail-fast behaviour stays reachable, and stays spelled `0`."""
        p = argparse.ArgumentParser()
        sim_common.add_capacity_wait_arg(p)
        self.assertEqual(p.parse_args([CANONICAL_FLAG, "0"]).wait_for_capacity, 0.0)
        req = sim_common.deck_request([{"id": "u", "deck": "u/deck.spice"}], "batch",
                                      timeout_s=42, capacity_wait_s=0, max_workers=8)
        self.assertNotIn("capacity_wait_s", req["batch"])

    def test_the_default_reaches_the_request_as_the_host_rule_value(self):
        req = sim_common.deck_request(
            [{"id": "u", "deck": "u/deck.spice"}], "batch", timeout_s=42,
            capacity_wait_s=sim_common.CAPACITY_WAIT_DEFAULT, max_workers=8)
        self.assertEqual(req["batch"]["capacity_wait_s"], 600.0)

    def test_no_runner_declares_the_flag_itself(self):
        """The guard against a twelfth copy: eleven runners each owned a declaration of
        one field, and two of them disagreed with the other nine about its default."""
        offenders = [f"{rel}:{n}: {text}"
                     for rel, src in runner_sources().items()
                     for n, text in parser_declarations_of(src, (CANONICAL_FLAG, DEPRECATED_ALIAS))]
        self.assertEqual(offenders, [],
                         "a runner declares the capacity-wait flag locally instead of "
                         "calling sim_common.add_capacity_wait_arg():\n  " + "\n  ".join(offenders))

    def test_the_guard_flags_a_duplicate_declaration_even_across_lines(self):
        src = ("p.add_argument(\n"
               "    \"--wait-for-capacity\",\n"
               "    type=float)\n"
               "q.add_argument('--capacity-wait', type=float)\n")
        self.assertEqual(parser_declarations_of(src, (CANONICAL_FLAG, DEPRECATED_ALIAS)),
                         [(1, CANONICAL_FLAG), (4, DEPRECATED_ALIAS)])

    def test_the_guard_accepts_forwarding_the_flag_to_klt(self):
        src = ("cmd = [\"klt\", \"sim\", \"--batch-set\", \"--wait-for-capacity\", str(w),\n"
               "       \"--max-in-flight\", \"2\"]\n"
               "sim_common.add_capacity_wait_arg(p)\n")
        self.assertEqual(parser_declarations_of(src, (CANONICAL_FLAG, DEPRECATED_ALIAS)), [])

    def test_every_runner_that_plumbs_the_field_is_in_this_file_s_table(self):
        """A new fleet runner joins the table above or fails here -- otherwise the
        contract silently stops covering the repo."""
        plumbing = {rel for rel, src in runner_sources().items() if "capacity_wait_s" in src}
        self.assertEqual(plumbing - set(CAPACITY_WAIT_RUNNERS), set(),
                         "a runner plumbs batch.capacity_wait_s but is not covered here")
        self.assertEqual(set(CAPACITY_WAIT_RUNNERS) - plumbing, set(),
                         "the table names a runner that no longer plumbs batch.capacity_wait_s")

    def test_each_covered_runner_reaches_the_flag_through_the_shared_helper(self):
        for rel, src in runner_sources().items():
            if rel not in CAPACITY_WAIT_RUNNERS:
                continue
            with self.subTest(rel):
                self.assertTrue(
                    "add_capacity_wait_arg(" in src or "add_common_args(" in src,
                    f"{rel} plumbs batch.capacity_wait_s without declaring the flag at all")

    def test_no_runner_reads_the_old_dest(self):
        """Six runners read `args.capacity_wait`; the consolidated flag's `dest` is
        `wait_for_capacity`, so a surviving read would raise AttributeError mid-submit."""
        offenders = [f"{rel}:{n}" for rel, src in runner_sources().items()
                     for n, line in enumerate(src.splitlines(), start=1)
                     if re.search(r"\bargs\.capacity_wait\b", line)]
        self.assertEqual(offenders, [], "a runner still reads the pre-#339 dest: "
                         + ", ".join(offenders))


class CapacityWaitFlagReachesEveryRunnersParser(unittest.TestCase):
    """Source guards cannot see a parser built inside `main()`, so drive each runner's
    real CLI in a subprocess.

    These runners submit to the Spot batch fleet, and a dispatch worker exports
    `KLT_SIM_BACKEND=batch`, so any argv a runner ACCEPTS launches a real campaign
    from the test suite -- `.github/workflows/self-checks.yml` drives this file, so that
    would be once per self-check run on every credentialed host.  Trusting each test to
    pick a safe argv is exactly what failed twice: the first version of this class
    probed `--wait-for-capacity 0.5`, a valid float that parsed, reached `cmd_run`, and
    submitted a live Monte Carlo campaign (job `klt-sim-aa1c808dee03`) on every run of
    this file while still reporting OK -- caught in review on PR #359.  The token
    pre-check that replaced it only promised its set for the positions today's probes
    place them in: `--run-id not-a-number`, the value of a bare string option, satisfies
    the set and is accepted by every runner in the table below (measured in issue
    #363 -- the runner built a 36-point campaign and attempted one `klt sim` per point,
    exiting 0).

    The guarantee is therefore environmental, independent of argv shape: every probe
    runs behind a *tripwire* `klt` that records and refuses the one verb that can
    submit (`sim`) -- and every other verb too, so no probe can execute the real
    tool.  No probe reaches `klt` at all (measured: every probe exits inside
    argparse; see TRIPWIRE_KLT's comment).  `cli()` asserts after every run that the
    tripwire stayed silent, naming the argv that reached it -- a probe whose argv
    argparse accepts fails the suite instead of submitting.  The expected argparse
    outcome is a required
    argument (`help` or `rejected`), so a future probe must state what argparse should
    have done and fails loudly if the runner accepted the argv instead; that also keeps
    the guarantee intact if a runner ever migrates to `parse_known_args`.  The token
    pre-check stays only as a cheap fail-fast -- see its comment for what it promises.

    Measured, on the issue-#363 worktree with a temporarily added
    `cli(rel, "--run-id", NOT_A_NUMBER, expect=...)` probe: the suite fails at the
    tripwire assertion naming the argv, the marker records every attempted `klt sim`,
    and `find sim/build -name batch-receipt.json` stays at 0 -- no fleet job id ever
    appears."""

    def setUp(self):
        path = klt_first(TRIPWIRE_KLT, os.environ["PATH"])
        self.tmp = tempfile.TemporaryDirectory(prefix="klt-tripwire-")
        self.addCleanup(self.tmp.cleanup)
        self.klt = TRIPWIRE_KLT
        self.tripwire_log = Path(self.tmp.name) / "tripwire.log"
        self.tripwire_log.touch()
        self.probe_path = path

    def cli(self, rel: str, *argv: str, expect: str):
        """Drive one runner's real CLI behind the tripwire, asserting the argparse
        outcome the probe declares: `help` (exit 0, usage on stdout, empty stderr) or
        `rejected` (exit 2, argparse's message on stderr)."""
        if expect not in ("help", "rejected"):
            self.fail(f"expect={expect!r} is not one of 'help'/'rejected'")
        self.assertTrue(
            SUBMIT_FREE_TOKENS.intersection(argv),
            f"refusing to run {rel} with {list(argv)}: this fast pre-check only fails "
            f"before any subprocess when a probe carries one of {sorted(SUBMIT_FREE_TOKENS)} "
            "in a position argparse rejects; the submit-free guarantee is the tripwire, "
            "not this set")
        p = subprocess.run(
            [sys.executable, "-I", str(REPO / "sim" / rel),
             *CAPACITY_WAIT_RUNNERS[rel], *argv],
            cwd=REPO, capture_output=True, text=True,
            env={**os.environ,
                 "PATH": self.probe_path,
                 "TRIPWIRE_LOG": str(self.tripwire_log)})
        tripped = self.tripwire_log.read_text()
        self.assertEqual(
            tripped, "",
            f"the tripwire klt was invoked by {rel} with {list(argv)} -- the probe "
            "reached `klt` instead of being stopped by argparse.  Nothing reached the "
            "real tool (the tripwire refuses every verb), but this argv is not "
            "probe-safe:\n"
            + tripped)
        if expect == "help":
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("usage:", p.stdout)
            self.assertEqual(p.stderr, "", "expected a clean --help run")
        else:
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertTrue(p.stderr.strip(), "expected argparse's rejection on stderr")
        return p

    def test_the_tripwire_refuses_sim_and_records_the_attempt(self):
        p = subprocess.run([str(self.klt), "sim", "req.json", "--backend", "batch"],
                           capture_output=True, text=True,
                           env={**os.environ, "TRIPWIRE_LOG": str(self.tripwire_log)})
        self.assertNotEqual(p.returncode, 0, p.stderr)
        self.assertIn("tripwire", p.stderr)
        self.assertIn("sim req.json", self.tripwire_log.read_text())

    def test_the_tripwire_answers_version_without_tripping(self):
        """So a version check cannot perturb a probe -- and a `--help` probe, which
        exits inside argparse, never reaches `klt` at all."""
        p = subprocess.run([str(self.klt), "--version"], capture_output=True, text=True,
                           env={**os.environ, "TRIPWIRE_LOG": str(self.tripwire_log)})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "klt 9.9.9-stub")
        self.assertEqual(self.tripwire_log.read_text(), "")

    def test_the_tripwire_refuses_every_verb_except_version(self):
        """Containment is absolute: no probe may execute the real, credentialed `klt`.
        Nothing on the probe path invokes `klt` before argparse (measured across all
        11 runners -- see TRIPWIRE_KLT's comment), so refusing every non-`--version`
        verb breaks nothing; a stand-in `klt` behind the tripwire proves it is never
        reached."""
        p = subprocess.run(
            [sys.executable, str(self.klt), "artifact", "put", "--help"],
            capture_output=True, text=True,
            env={**os.environ, "PATH": f"{self.klt.parent}{os.pathsep}{BEHIND_KLT.parent}",
                 "TRIPWIRE_LOG": str(self.tripwire_log)})
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn("tripwire", p.stderr)
        self.assertNotIn("delegated", p.stdout)
        self.assertIn("artifact put --help", self.tripwire_log.read_text())

    def test_the_stand_in_behind_the_tripwire_answers_when_it_is_reached(self):
        """What keeps the test above honest on either mount type.  Reached through PATH
        lookup alone, with nothing in front to refuse on its behalf, the stand-in
        answers -- so its silence behind the tripwire is the tripwire's doing, not a
        lookup that could not have reached it (issue #539: a stand-in written into the
        temporary directory is unreachable where TMPDIR is mounted noexec)."""
        p = subprocess.run(["klt", "artifact", "put", "--help"], capture_output=True, text=True,
                           env={**os.environ, "PATH": str(BEHIND_KLT.parent),
                                "TRIPWIRE_LOG": str(self.tripwire_log)})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "delegated artifact put --help\n")
        self.assertEqual(self.tripwire_log.read_text(), "")

    def test_a_valid_float_value_alone_is_refused_before_any_subprocess(self):
        """PR #359's original regression: `--wait-for-capacity 0.5` parses and submits,
        so the pre-check must refuse it inside the test process -- proven here by
        arming `subprocess.run` to fail the test if it is ever reached."""
        def explode(*a, **k):
            raise AssertionError("subprocess.run was reached")
        with unittest.mock.patch.object(subprocess, "run", side_effect=explode):
            with self.assertRaises(AssertionError) as caught:
                self.cli("temp-core-accuracy-mc/run_accuracy_mc.py",
                         CANONICAL_FLAG, "0.5", expect="rejected")
        self.assertIn("refusing to run", str(caught.exception))
        self.assertNotIn("subprocess.run was reached", str(caught.exception))

    def test_cli_fails_when_the_tripwire_was_tripped(self):
        """The companion to the pre-check test above: `cli()`'s post-probe assertion
        fires on a non-empty marker, so a probe that DID reach `klt` fails the suite.
        Hermetic by construction -- the runner is driven with `--help`, which exits
        inside argparse and never invokes anything, so the only possible failure is
        the marker this test armed; it needs no `klt` and no credentials."""
        self.tripwire_log.write_text("sim req.json\n")
        with self.assertRaises(AssertionError) as caught:
            self.cli("bias-core-op-branch/run_op_branch.py", "--help", expect="help")
        self.assertIn("reached `klt`", str(caught.exception))

    def test_an_argv_argparse_accepts_fails_the_suite_at_the_tripwire(self):
        """The direct testbench for this class's guarantee: `--run-id not-a-number`
        parses on every runner (see SUBMIT_FREE_TOKENS), so an argv argparse ACCEPTS
        must fail the suite at `cli()`'s tripwire assertion -- the probe reached
        `klt` at the capability gate (`klt artifact put --help`, via
        evidence_store.preflight_or_exit, the first `klt` an accepted argv gets to)
        instead of being stopped by argparse.  The tripwire refused it, so no
        campaign is built and nothing reaches the real tool; measured idempotent
        (0.1 s, no sim/build, clean `git status`).

        That gate is broker-gated: with $KLT_ARTIFACT_BROKER unset, preflight()
        raises before any `klt` call and the tripwire never trips.  #415 therefore
        skipped the test unless the host had a broker setting and a real `klt`,
        which left the regression unexercised in ordinary CI.  preflight() only
        consults the setting -- the probe goes to `klt` by bare name, and the
        tripwire answers it -- so a test-local dummy value is all the test needs,
        and it runs everywhere (issue #499).  What keeps the dummy from passing for
        a different reason is the marker's exact content: one line, and it is the
        capability probe itself."""
        with unittest.mock.patch.dict(os.environ, {"KLT_ARTIFACT_BROKER": "tripwire-test.invalid"}):
            with self.assertRaises(AssertionError) as caught:
                self.cli("temp-core-accuracy-mc/run_accuracy_mc.py",
                         "--run-id", NOT_A_NUMBER, expect="rejected")
        msg = str(caught.exception)
        self.assertIn("reached `klt`", msg)
        self.assertIn("artifact put --help", msg)
        self.assertEqual(self.tripwire_log.read_text(), "artifact put --help\n")

    def test_every_probe_subprocess_runs_behind_the_tripwire(self):
        """The guard is wired into the environment, not asserted per argv: whatever the
        probe's argv turns out to be, its subprocess gets the tripwire first on PATH
        and the marker path in the environment."""
        seen = {}

        def record(*a, **k):
            seen.update(k)
            return argparse.Namespace(returncode=0, stdout="usage: x", stderr="")

        with unittest.mock.patch.object(subprocess, "run", side_effect=record):
            self.cli("bias-core-op-branch/run_op_branch.py", "--help", expect="help")
        self.assertTrue(seen["env"]["PATH"].startswith(f"{self.klt.parent}{os.pathsep}"),
                        seen["env"]["PATH"])
        self.assertEqual(seen["env"]["TRIPWIRE_LOG"], str(self.tripwire_log))

    def test_every_runner_names_the_canonical_flag_in_its_own_help(self):
        for rel in CAPACITY_WAIT_RUNNERS:
            with self.subTest(rel):
                p = self.cli(rel, "--help", expect="help")
                self.assertIn(CANONICAL_FLAG, p.stdout)

    def test_no_runner_advertises_the_deprecated_alias(self):
        """One name in `--help`, so an operator learns the spelling the host rule uses."""
        for rel in CAPACITY_WAIT_RUNNERS:
            with self.subTest(rel):
                self.assertNotIn(DEPRECATED_ALIAS,
                                 self.cli(rel, "--help", expect="help").stdout)

    def test_every_runner_still_accepts_the_deprecated_alias(self):
        """Six runners shipped under `--capacity-wait` and READMEs, operator notes and
        earlier records cite it, so it must keep parsing -- `invalid float value` (the
        flag was accepted, the value was not) and never `unrecognized arguments`."""
        for rel in CAPACITY_WAIT_RUNNERS:
            for flag in (CANONICAL_FLAG, DEPRECATED_ALIAS):
                with self.subTest(f"{rel} {flag}"):
                    err = self.cli(rel, flag, NOT_A_NUMBER, expect="rejected").stderr
                    self.assertIn("invalid float value", err)
                    self.assertNotIn("unrecognized arguments", err)

    def test_the_old_int_typed_runner_now_takes_a_fractional_wait(self):
        """`run_accuracy_mc.py` alone typed the flag `int`; the field is seconds and
        `sim_common` types it `float`, so the odd one out is now normalised.

        `0.5` cannot be probed the way the alias is, because it is a *valid* float: on its
        own the parser accepts it and `cmd_run` submits.  So pair it with an unrecognised
        option.  argparse converts each option's value as it consumes it and only reports
        leftovers once the whole argv is walked, so the two outcomes separate cleanly:
        `type=int` fails first and names the value (`invalid int value: '0.5'`), while
        `type=float` gets past conversion and dies on the leftover instead.  Requiring
        that leftover error is what makes this a test rather than a tautology -- the
        absence of an `invalid value` message is also satisfied by a crash, a capacity
        refusal or a completed fleet job."""
        rel = "temp-core-accuracy-mc/run_accuracy_mc.py"
        p = self.cli(rel, CANONICAL_FLAG, "0.5", UNRECOGNISED_PROBE, expect="rejected")
        self.assertNotIn("invalid int value", p.stderr)
        self.assertNotIn("invalid float value", p.stderr)
        self.assertIn("unrecognized arguments", p.stderr)
        self.assertIn(UNRECOGNISED_PROBE, p.stderr)


# ---------------------------------------------------------------------------
# fixture selection (issue #539)
# ---------------------------------------------------------------------------


class FixtureSelection(FixtureSelectionTests, unittest.TestCase):
    """Every `setUp` that puts a `klt` fixture on PATH selects it, or stops.

    A fixture that is merely first on PATH is not enough.  Where it cannot be executed,
    PATH lookup goes on to the next entry and whatever `klt` is there answers -- on a
    dispatch worker, the installed client.  So each `setUp` checks what `klt` resolves
    to -- on the PATH its own subprocesses will get: the submit class changes the
    parent's PATH, the probe class builds a child PATH from it -- and that the fixture
    executes, before the first call.  When either fails it stops, naming the expected
    and the resolved path.

    The tests are the shared ones (klt_fixture.py); TARGETS names the two `setUp`
    methods they exercise, so running this file alone still covers both."""

    SUBMITS = (SubmitWithStubbedKlt, "test_one_submit_for_the_whole_grid_not_one_per_point")
    PROBES = (CapacityWaitFlagReachesEveryRunnersParser, "test_the_tripwire_refuses_sim_and_records_the_attempt")
    TARGETS = ((SUBMITS, STUB_KLT), (PROBES, TRIPWIRE_KLT))


if __name__ == "__main__":
    unittest.main()
