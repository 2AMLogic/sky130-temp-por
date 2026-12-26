#!/usr/bin/env python3
"""Copy the rails' submit directories from the scratch the rails ran in into the scratch the one-corner chains ran
in, so build_submits.py and collect-legs.sh, which read one directory, see every request of this window.

usage: merge_scratch.py <rails-scratch> <chains-scratch>

Copies, preserving timestamps: each request's directory, its extracted netlist, its timeline and its attempt
files. Nothing already in the destination is replaced.
"""
import shutil
import sys
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
names = [p.name.removeprefix("ramp-") for p in src.glob("ramp-*") if p.is_dir() and "-request" not in p.name and len(p.name.split("-")) == 2]
copied = 0
for p in src.iterdir():
    rel = None
    if p.is_dir() and p.name in {f"ramp-{n}" for n in names}:
        rel = p.name
    elif p.is_file() and (p.name.endswith(".timeline") or p.name.endswith(".pex.spice")):
        rel = p.name
    elif p.is_file() and p.parent.name == "att":
        rel = f"att/{p.name}"
    if rel is None:
        continue
    target = dst / rel
    if target.exists():
        continue
    target.parent.mkdir(parents=True, exist_ok=True)
    (shutil.copytree if p.is_dir() else shutil.copy2)(p, target)
    copied += 1
(dst / "att").mkdir(exist_ok=True)
for p in (src / "att").glob("*"):
    target = dst / "att" / p.name
    if not target.exists():
        shutil.copy2(p, target)
        copied += 1
print(f"copied {copied} entries from {src} into {dst}")
