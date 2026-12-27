#!/usr/bin/env python3
"""Copy the requests' submit directories, timelines and attempt files from one scratch directory of the window into
another, so build_submits.py and collect-legs.sh, which read one directory, see every request of the window.

usage: merge_scratch.py --record DIR <from-scratch> <into-scratch>

The requests are the record's declared ones. Copies, preserving timestamps: each request's directory, its extracted
netlist, its timeline and the attempt files. Nothing already in the destination is replaced. A run directory, a
timeline or an attempt file of a request the record does not declare is refused.
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


declared = load("declared", HERE / "declared.py")


def merge(src: Path, dst: Path, names: list[str]) -> int:
    """Copy what the scratch ``src`` holds of ``names`` into ``dst``; returns the number of entries copied."""
    undeclared = declared.undeclared(src, names)
    if undeclared:
        raise declared.Refused(f"{src} holds evidence of a request the record does not declare: {', '.join(undeclared)}")
    copied = 0
    for name in names:
        entries = [(src / name, Path(name)), (src / f"{name}.timeline", Path(f"{name}.timeline")), (src / f"{name}.pex.spice", Path(f"{name}.pex.spice"))]
        entries += [(p, Path("att") / p.name) for p in (src / "att").glob(f"{name}.attempt*")]
        for path, rel in entries:
            if not path.exists() or (dst / rel).exists():
                continue
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if path.is_dir() else shutil.copy2)(path, dst / rel)
            copied += 1
    return copied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--record", metavar="DIR", required=True, help="the record directory under layout/temp_por_top/pex/records/, or its name: its pextb-grid/ declares the requests")
    parser.add_argument("source", help="the scratch directory to copy from")
    parser.add_argument("target", help="the scratch directory to copy into; nothing already there is replaced")
    args = parser.parse_args(argv)
    src, dst = Path(args.source), Path(args.target)
    try:
        if not src.is_dir():
            raise declared.Refused(f"scratch directory {src} does not exist")
        if not dst.is_dir():
            raise declared.Refused(f"scratch directory {dst} does not exist")
        record = declared.record_path(args.record)
        rails, corners = declared.declared(record)
        copied = merge(src, dst, [*rails, *corners])
    except declared.Refused as e:
        print(f"refusing to copy: {e}", file=sys.stderr)
        return 1
    (dst / "att").mkdir(exist_ok=True)
    print(f"copied {copied} entries from {src} into {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
