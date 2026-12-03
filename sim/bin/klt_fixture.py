#!/usr/bin/env python3
"""Shared `klt` fixture selection for the two standalone stub-`klt` suites.

sim/bin/test_corner_run_batch.py and sim/bin/test_deck_transport.py each put a
tracked `klt` fixture (sim/bin/fixtures/*/klt) first on PATH in `setUp`.  Since
issue #539 every such `setUp` selects its fixture before the first call: `klt` must
resolve to it on the PATH its own subprocesses will get, and it must execute there.
Where the fixture cannot be executed, PATH lookup goes on to the next entry and
whatever `klt` is there answers -- on a dispatch worker, the installed client.

One copy of that check, and of the tests that pin it, lives here (issue #602), so a
change to how a fixture is selected or probed lands once.  This module is
importable, not runnable: each suite names in its own `TARGETS` the `setUp` methods
to exercise, so running either file directly still tests its own setup methods.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

KLT_VERSION = "klt 9.9.9-stub"


def klt_first(fixture: Path, path: str) -> str:
    """`path` with the fixture's directory first on it, for a caller that runs `klt` by
    bare name on that PATH -- provided `klt` resolves to the fixture there and the
    fixture executes.  Otherwise raise, naming the expected and the resolved path, so
    the caller stops before its first call instead of reaching a later `klt`.

    Resolving is not enough.  Which entry answers is decided by `execve`, and a
    `noexec` mount refuses the fixture whatever its permission bits say, so lookup
    then goes on to the next entry.  Hence the probe, which starts the fixture itself
    by its own path and nothing else."""
    path = f"{fixture.parent}{os.pathsep}{path}"
    resolved = shutil.which("klt", path=path)
    if resolved != str(fixture):
        raise RuntimeError(f"`klt` on PATH is not the test fixture: expected {fixture}, resolved {resolved}")
    try:
        probe = subprocess.run([str(fixture), "--version"], capture_output=True, text=True)
    except OSError as exc:
        probe = argparse.Namespace(returncode=None, stdout="", stderr=str(exc))
    if (probe.returncode, probe.stdout.strip()) != (0, KLT_VERSION):
        raise RuntimeError(
            f"`klt` on PATH resolves to the test fixture but it does not execute here: "
            f"expected {fixture} to answer `{KLT_VERSION}` to --version, resolved {resolved}, "
            f"got exit {probe.returncode}, stdout {probe.stdout.strip()!r}, stderr {probe.stderr.strip()!r}")
    return path


class FixtureSelectionTests:
    """Every `setUp` that puts a `klt` fixture on PATH selects it, or stops.

    A fixture that is merely first on PATH is not enough.  Where it cannot be executed,
    PATH lookup goes on to the next entry and whatever `klt` is there answers -- on a
    dispatch worker, the installed client.  So each `setUp` checks what `klt` resolves
    to -- on the PATH its own subprocesses will get -- and that the fixture executes,
    before the first call.  When either fails it stops, naming the expected and the
    resolved path.

    A mixin, not a test case of its own: a suite lists in `TARGETS` one
    `((class, test name), fixture)` entry per `setUp` that puts a fixture on PATH --
    the class is instantiated on that test name and its `setUp()` run -- and inherits
    these tests by subclassing alongside `unittest.TestCase`."""

    def stopped_setup(self, target, resolved, probe):
        """Run `target`'s `setUp()` with `klt` resolving to `resolved` and the fixture's
        `--version` probe answering `probe`; return the message it stopped with and the
        two mocks, after checking that it stopped *in setup*: no subprocess started,
        and the environment is exactly as it was."""
        case, name = target
        with mock.patch.dict(os.environ), \
             mock.patch.object(subprocess, "Popen") as popen, \
             mock.patch.object(shutil, "which", return_value=resolved) as which, \
             mock.patch.object(subprocess, "run", **probe) as run:
            before = dict(os.environ)
            with self.assertRaises(RuntimeError) as caught:
                case(name).setUp()
            self.assertEqual(dict(os.environ), before)
            popen.assert_not_called()
        return str(caught.exception), which, run

    def test_setup_stops_when_klt_is_missing_or_resolves_elsewhere(self):
        """The two ways lookup fails: nothing on PATH answers to `klt`, or something
        other than the fixture does.  The check is made on the PATH the target's own
        subprocesses will use; the message names both paths, and nothing is started."""
        for target, fixture in self.TARGETS:
            for resolved in (None, "/elsewhere/on/PATH/klt"):
                with self.subTest(case=target[0].__name__, resolved=resolved):
                    msg, which, run = self.stopped_setup(target, resolved, {})
                    which.assert_called_once_with(
                        "klt", path=f"{fixture.parent}{os.pathsep}{os.environ['PATH']}")
                    run.assert_not_called()
                    self.assertIn(f"expected {fixture}", msg)
                    self.assertIn(f"resolved {resolved}", msg)

    def test_setup_stops_when_the_fixture_does_not_execute_here(self):
        """Probe only the resolved fixture by its own path. Setup must stop if the
        probe cannot start, exits unsuccessfully, or reports the wrong version."""
        for target, fixture in self.TARGETS:
            outcomes = {
                "execve refused": {"side_effect": PermissionError(13, "Permission denied", str(fixture))},
                "nonzero exit": {"return_value": argparse.Namespace(returncode=1, stdout="", stderr="")},
                "wrong version": {"return_value": argparse.Namespace(returncode=0, stdout="klt 0.0.0", stderr="")},
            }
            for name, outcome in outcomes.items():
                with self.subTest(case=target[0].__name__, name=name):
                    msg, _, run = self.stopped_setup(target, str(fixture), outcome)
                    run.assert_called_once_with([str(fixture), "--version"], capture_output=True, text=True)
                    self.assertIn(str(fixture), msg)
