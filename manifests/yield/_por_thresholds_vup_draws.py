#!/usr/bin/env python3
"""Shared draw traversal for this directory's two `por-thresholds` `klt yield` builders.

`build_por_thresholds_vup_samples.py` (issue #458) and `build_por_thresholds_vup_yield.py`
(issue #749) each turn a committed mismatch-Monte-Carlo record into the sample-set document
`klt yield` grades, and both walk a corner's draws by the same rules.  Those rules live here,
once (issue #823), so a replay cannot drift between the two builders on what counts as a
sample and what counts as a failure:

  * the record's own `valid` flag decides.  Exactly `True` is a sample; anything else is an
    excluded draw, which is a failure the caller counts and never a sample;
  * a valid draw's `vup` is carried as the record stores it, in record order.  A valid draw
    carrying no number (missing, `None`, a boolean, a string) is refused: a sample set must
    never carry a `null` or invented value;
  * a draw's operating corner is its `corner_id` minus the `/mc<n>` index.

Each builder keeps its own accounting and provenance, and chooses which draws name a
`source_corners` entry: the predecessor lists the origins of its valid draws alone, the
successor those of every returned draw.  Each builder's test file pins its own choice.

The builders are scripts, not a package, and are run as `python3 -I <builder>`, which keeps
the script's directory off `sys.path`; an importer puts this file's directory on `sys.path`
itself before importing it by bare module name.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

_MC_SUFFIX = re.compile(r"/mc\d+$")


def origin_corner(corner_id: str) -> str:
    """The operating corner a draw came from: its id minus the `/mc<n>` index.

    `klt yield` reads each `source_corners` entry as a distinct population and warns of
    pooled worst-case yield; N draws of one corner are one population."""
    return _MC_SUFFIX.sub("", corner_id)


class Draw(NamedTuple):
    """One draw of a corner as `draws` hands it to a builder."""
    sample: dict
    vup: float | None
    origin: str


def draws(corner: dict, where: str) -> Iterator[Draw]:
    """Walk a corner's draws in record order.

    Each `Draw` carries the record's own `sample` unmodified, the draw's numeric `vup` in
    volts or `None` when the record excluded it, and its `origin` operating corner.  A valid
    draw that carries no number is refused."""
    for s in corner["samples"]:
        origin = origin_corner(str(s.get("corner_id")))
        if s.get("valid") is not True:
            yield Draw(s, None, origin)
            continue
        vup = s.get("vup")
        if not isinstance(vup, (int, float)) or isinstance(vup, bool):
            raise ValueError(
                f"{where}: sample {s.get('sample')} is valid but carries no "
                f"numeric vup ({vup!r}); refusing to build a sample set from it")
        yield Draw(s, float(vup), origin)
