"""The requests a record declares, for the fleet helpers of the reltol=1e-4 submit window (issue #845).

A record's ``pextb-grid/`` is its declaration: ``request-ramp-<rail>.json`` for a rail and
``request-ramp-<rail>-<corner>.json`` for a one-corner request, read by the rule the comparison harness uses
(``compare_reltol.derive_supplementary``). No fleet helper carries a corner table, a record name, a scratch
path or a client commit; each takes them as arguments (``window_args``), and one that finds a timeline, a run
directory or an attempt file of a request the record does not declare refuses it (``undeclared``).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cr = load("compare_reltol", HERE.parent / "compare_reltol.py")
#: A run directory, a timeline or an attempt file under the scratch directory, named by the request it belongs to.
EVIDENCE = ("ramp-*/", "*.timeline", "att/*")


class Refused(Exception):
    """The helper refuses to run: the message says why."""


def record_path(arg: str) -> Path:
    """The record directory ``--record`` names: a name with no path separator is looked up under ``records/``, any
    other argument is taken as a path (so a throwaway copy can stand in). It must hold ``pextb-grid/``."""
    if os.path.basename(arg) == arg and not Path(arg).is_dir():
        path = cr.RECORDS / arg
    else:
        path = Path(arg).resolve()
    if not (path / "pextb-grid").is_dir():
        raise Refused(f"{arg} is not a record directory holding pextb-grid/")
    return path


def declared(record: Path) -> tuple[list[str], dict[str, str]]:
    """The record's rails (``ramp-<rail>``, in ``compare_reltol.RAILS`` order, those with a file) and its one-corner
    requests (request name -> corner, in name order). A file under ``pextb-grid/`` that names neither is refused, as
    the harness refuses it."""
    rails = [f"ramp-{rail}" for rail in cr.RAILS if (record / "pextb-grid" / f"request-ramp-{rail}.json").is_file()]
    try:
        corners = cr.derive_supplementary(record)
    except cr.CheckError as e:
        raise Refused(str(e)) from None
    if not rails:
        raise Refused(f"{record} declares no rail request under pextb-grid/")
    return rails, dict(sorted(corners.items()))


def corner(name: str) -> str:
    """The corner a one-corner request's name declares: ``ramp-2p970-ffn40c`` is ``ff/2.970V/-40C``."""
    m = cr.ONE_CORNER_REQUEST.fullmatch(name)
    if m is None or m["rail"] not in cr.RAILS:
        raise Refused(f"{name} is not a one-corner request of the control's rails")
    temp = -int(m["temp"]) if m["cold"] else int(m["temp"])
    return f"{m['proc']}/{cr.RAILS[m['rail']]}/{temp}C"


def label(name: str) -> str:
    """The ledger's ``target`` of a request: ``2.970V rail`` or ``one corner ff/2.970V/-40C``."""
    return f"{cr.RAILS[name.removeprefix('ramp-')]} rail" if name.removeprefix("ramp-") in cr.RAILS else f"one corner {corner(name)}"


def undeclared(scratch: Path, names: list[str]) -> list[str]:
    """The requests that a run directory, a timeline or an attempt file under ``scratch`` names and ``names`` (the
    record's declared requests) does not include, sorted."""
    found = set()
    for pattern in EVIDENCE:
        for path in scratch.glob(pattern):
            name = path.name
            if ".attempt" in name:
                name = name.split(".attempt", 1)[0]
            found.add(name.removesuffix(".timeline"))
    return sorted(found - set(names))


def window_args(parser: argparse.ArgumentParser) -> None:
    """The arguments that point a helper at a window: the record and the scratch directory, both required."""
    parser.add_argument("--record", metavar="DIR", required=True, help="the record directory under layout/temp_por_top/pex/records/, or its name: its pextb-grid/ declares the requests")
    parser.add_argument("--scratch", metavar="DIR", required=True, help="the window's scratch directory, where the submits wrote")
