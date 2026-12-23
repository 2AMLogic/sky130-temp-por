#!/usr/bin/env python3
"""Shared `klt` fixture selection and test helpers for the standalone `sim/bin` suites.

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

Since issue #717 the helpers those two suites and the two `sim_common` deck suites
(test_sim_common_deck_report.py, test_sim_common_deck_scaffold.py) had each copied
live here too -- `load`, `make_pdk` and `fake_netlist` -- with
`SharedHelperDefinitionsTests` pinning each to one definition under `sim/bin`.
`test_pdk_pin.py` keeps its own `load`: its import policy differs (the loaded file's
directory goes on `sys.path`, the module is not registered), and leaving it local
keeps an import-policy option off the shared helper.  Every importer puts `sim/bin`
on `sys.path` before importing this, as `sim_common` requires as well.

Since issue #773 one more helper lives here, `into_receipt`: the submit hands klt its
`klt.stderr` as a file instead of capturing stderr, so a `subprocess.run` stand-in that
answers with `CompletedProcess.stderr` has to write it there itself.  Every suite that
fakes the submit imports it -- the `sim/bin` ones, and the runner suites that reach the
same submit through their driver (test_replay.py, test_brownout.py).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import sim_common

BIN = Path(__file__).resolve().parent
KLT_VERSION = "klt 9.9.9-stub"

cr = sim_common.load_corner_run()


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


def into_receipt(effect):
    """`effect` as the submit's `subprocess.run`: a stand-in that also writes klt's stderr into the receipt it is handed.

    Since issue #773 `submit_prepared` captures no stderr.  It opens `klt.stderr` and
    hands that file to klt as `stderr=`, so what a stand-in returns as
    `CompletedProcess.stderr` -- or raises as `TimeoutExpired.stderr` -- no longer
    reaches the receipt: the stand-in must write it there as klt does, or every receipt
    a suite reads back is empty.  `effect` is what `mock.patch.object(subprocess, "run",
    ...)` would otherwise have taken as `return_value` or `side_effect`: a
    `CompletedProcess` to return, an exception to raise, or a callable called with the
    same arguments.  Patch with `side_effect=into_receipt(effect)`.

    Only a writable `stderr` is written to.  The attach and job-status calls still
    capture theirs (`capture_output`), so one stand-in answers those as it always did.
    """
    def spill(sink, text):
        if hasattr(sink, "write") and text:
            sink.write(text.encode() if isinstance(text, str) else text)

    def run(cmd, *args, **kw):
        sink = kw.get("stderr")
        if callable(effect):
            try:
                got = effect(cmd, *args, **kw)
            except subprocess.TimeoutExpired as exc:
                spill(sink, exc.stderr)
                raise
            spill(sink, getattr(got, "stderr", None))
            return got
        spill(sink, getattr(effect, "stderr", None))
        if isinstance(effect, BaseException):
            raise effect
        return effect
    return run


def load(path: Path, name: str):
    """Import a `run_*.py` whose filename is not an identifier-friendly module name.

    Registers the module in `sys.modules` under `name` before executing it, as `import`
    does, and leaves `sys.path` alone.  `test_pdk_pin.py` loads `design/netlist.py` by the
    other policy -- that file's directory on `sys.path`, nothing registered -- and keeps
    its own loader for it, so this one carries no import-policy option."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def make_pdk(commit: str | None = None) -> "cr.Pdk":
    """A PDK at a root nothing will read, matching the pin unless `commit` says otherwise."""
    pin = cr.load_pin()
    root = Path("/nonexistent/pdk-root")
    return cr.Pdk(pin=pin, root=root, variant="sky130A", dir=root / "sky130A",
                  installed_commit=pin["open_pdks_commit"] if commit is None else commit,
                  lib_file=root / "sky130A" / pin["ngspice_lib"])


def fake_netlist(schematic: Path, out_dir: Path, pdk) -> Path:
    """Stand in for `klt netlist`: the file `netlist_with_klt()` would have produced."""
    out_dir.mkdir(parents=True, exist_ok=True)
    produced = out_dir / (schematic.stem + ".spice")
    produced.write_text("* testbench netlist, as `klt netlist` would have written it\nV1 VDD 0 3.3\nR1 VDD 0 1k\n.end\n")
    return produced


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


class SharedHelperDefinitionsTests(unittest.TestCase):
    """`load`, `make_pdk`, `fake_netlist` and `into_receipt` are each defined once under `sim/bin`: here.

    Until issue #717 every suite that needed one carried its own copy -- four `make_pdk`s,
    three campaign loaders and two netlist stand-ins -- and they had already drifted
    (`make_pdk` gained a `commit` override in one copy only), so a change to the `Pdk`
    constructor or to the stand-in had to be found in two to four places, and a copy it
    missed failed only in its own suite.  This refuses a copy re-added to any suite.

    `load` is deliberately two: `test_pdk_pin.py` keeps its own, whose import policy
    differs -- the loaded file's directory goes on `sys.path` and nothing is registered
    in `sys.modules` -- so that the shared helper carries no import-policy option.

    A test case of its own, unlike `FixtureSelectionTests`: a suite that imports these
    helpers imports this by name too, and unittest collects it from there, so every
    standalone run (how CI runs each suite) carries the guard.  Source matching only: a
    module-level `def` is what is counted, the same as `git grep -nE '^def ...\\b'`.
    """

    DEFINED_IN = {
        "load": {"klt_fixture.py", "test_pdk_pin.py"},
        "make_pdk": {"klt_fixture.py"},
        "fake_netlist": {"klt_fixture.py"},
        "into_receipt": {"klt_fixture.py"},
    }

    def test_each_helper_is_defined_only_where_registered(self):
        for helper, allowed in self.DEFINED_IN.items():
            with self.subTest(helper=helper):
                hits = [f"{p.relative_to(BIN).as_posix()}:{n}"
                        for p in sorted(BIN.rglob("*.py"))
                        for n, line in enumerate(p.read_text().splitlines(), start=1)
                        if re.match(rf"^def {helper}\b", line)]
                # One entry per hit, repeats kept: a second `def` in a registered file
                # must fail, not collapse into the same path.
                self.assertEqual(sorted(hit.rsplit(":", 1)[0] for hit in hits), sorted(allowed),
                                 f"`{helper}` must be defined only in {sorted(allowed)}; found:\n  "
                                 + "\n  ".join(hits))
