#!/usr/bin/env python3
"""Targeted tests for sim/glitch-top/run_glitch_unresolved.py (issue #811).  No simulation, no fleet, standard library only.

    python3 -I sim/glitch-top/selftest/test_glitch_unresolved.py
"""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import run_glitch_unresolved as ru  # noqa: E402

HEAD = ru.cr.git("rev-parse", "--verify", "HEAD^{commit}")
MAN = ru.sim_common.load_manifest(ru.rs.MANIFEST)
P = {"group": "cube"}
ANSWERED = {"info": {"job_id": "j"}}


class Points(unittest.TestCase):
    def test_the_53_points_and_their_groups(self):
        pts = ru.points(HEAD)
        unresolved = [p for p in pts if p["role"] != "control"]
        self.assertEqual(len(unresolved), 53)
        self.assertEqual(Counter(p["group"] for p in unresolved), {"slew": 45, "cube": 6, "por_raw": 2})
        self.assertEqual({(p["tag"], p["id"]) for p in pts if p["role"] == "pilot"}, set(ru.PILOTS.values()))
        self.assertTrue(all(p["klu"]["verdict"] == "PASS" for p in pts if p["role"] == "control"))

    def test_narrowing_changes_the_corner_matrix_only(self):
        archived = {"corners": {"process": ["tt", "ss"], "supply_v": {"vset": [2.97, 3.3]}, "temperature_c": [-40, 27]}, "analysis": 1}
        one = ru.narrowed(archived, ru.corner_of(MAN, "ss_125c_3.30v"))
        self.assertEqual(one["corners"], {"process": ["ss"], "supply_v": {"vset": [3.3]}, "temperature_c": [125]})
        self.assertEqual(one["analysis"], 1)
        self.assertEqual(archived["corners"]["process"], ["tt", "ss"])

    def test_at_most_keeps_the_first_units_in_order_and_leaves_the_list(self):
        todo = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
        self.assertIs(ru.at_most(todo, 0), todo)
        self.assertEqual(ru.at_most(todo, 2), [{"name": "a"}, {"name": "b"}])
        self.assertEqual(ru.at_most(todo, 9), todo)
        self.assertEqual(todo, [{"name": "a"}, {"name": "b"}, {"name": "c"}])


class Status(unittest.TestCase):
    def status(self, disposition, res=ANSWERED, control_ok=True):
        return ru.status_of(P, {"disposition": disposition, "basis": "b"}, res, control_ok, {})[0]

    def test_only_an_agreeing_physical_pass_with_good_controls_resolves(self):
        self.assertEqual(self.status("SOLVER-ARTIFACT"), "resolved")
        self.assertEqual(self.status("SOLVER-ARTIFACT", control_ok=False), "still unresolved")
        for d in ("PHYSICAL-LANDING-DISAGREES", "NONPHYSICAL-IN-EVERY-RUN", "UNRESOLVED", "UNGRADED"):
            self.assertEqual(self.status(d), "still unresolved")

    def test_a_point_without_a_fleet_job_is_not_run(self):
        self.assertEqual(self.status("UNGRADED", res=None), "not run")
        self.assertEqual(self.status("UNGRADED", res={"info": {"job_id": None}}), "not run")

    def test_the_reason_separates_a_closed_gate_from_a_closed_session(self):
        row = {"disposition": "UNGRADED", "basis": "b"}
        gated = ru.status_of(P, row, None, True, {"cube": {"proceed": False, "pilot": "p", "outcome": "NONPHYSICAL"}})[1]
        unattempted = ru.status_of(P, row, None, True, {"cube": {"proceed": True, "pilot": "p", "outcome": "PASS"}})[1]
        self.assertIn("did not land physical: NONPHYSICAL", gated)
        self.assertIn("never submitted", unattempted)
        self.assertNotIn("did not land physical", unattempted)


if __name__ == "__main__":
    unittest.main()
