#!/usr/bin/env python3
"""Ask the submit runners of a scratch directory to stop at their next submission boundary.

Writes ``<scratch>/STOP``, which ``submit-rail.sh``, ``submit-request.sh`` and
``chain-requests.sh`` read before starting an attempt. No process is signalled: an
attempt in flight runs to its own end (up to its capacity wait), so no launch is cut.
For re-runs only; the script used to stop clients in this record's window is described
in the README.

usage: stop-rail.py <scratch>
"""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit(__doc__)
(Path(sys.argv[1]) / "STOP").touch()
print("STOP written; each runner exits before its next attempt")
