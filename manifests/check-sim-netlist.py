#!/usr/bin/env python3
"""Check the netlist preserved beside a batch klt report against its input hash."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="path to the preserved klt-report.json")
    report = parser.parse_args().report
    netlist = report.with_name("netlist.spice")
    try:
        recorded = json.loads(report.read_bytes())["provenance"]["input"]["content_hash"]
        actual = "sha256:" + hashlib.sha256(netlist.read_bytes()).hexdigest()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Cannot verify {netlist} against {report}: {exc}")
    if actual != recorded:
        sys.exit(f"{netlist} hashes to {actual} but {report} records {recorded}")
    print(f"{netlist} matches {report} ({actual})")


if __name__ == "__main__":
    main()
