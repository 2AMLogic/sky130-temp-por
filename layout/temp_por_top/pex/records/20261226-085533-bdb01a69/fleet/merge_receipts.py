#!/usr/bin/env python3
"""Copy the one-corner requests' launch receipts and submit manifests from the sibling scratch directories into the
rail's scratch directory, so build_submits.py (which reads one scratch directory) counts every launch."""
import shutil
from pathlib import Path

base = Path("/tmp/issue-454-reltol-grid-1226-r4")
for d in ("r4b", "r4c", "r4d"):
    src = Path(f"/tmp/issue-454-reltol-grid-1226-{d}")
    for pattern in ("ramp-*/00-request-ramp-*/*/batch-receipt.json", "ramp-*/pex-submit.json", "ramp-*/00-request-ramp-*/*/batch-shards.json"):
        for p in src.glob(pattern):
            rel = p.relative_to(src)
            dst = base / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            print("copied", d, rel)
