#!/usr/bin/env python3
"""Export ngspice netlists from the xschem sources in ``design/`` via ``klt netlist``.

    python3 design/netlist.py            # regenerate design/netlist/*.spice
    python3 design/netlist.py --check    # verify committed netlists are current
    python3 design/netlist.py --cell bias_core

Every ``design/*.sch`` cell is netlisted **as a ``.subckt``** (never as a flat
deck) into ``design/netlist/<cell>.spice``:

* ``temp_por_top.spice`` carries the whole hierarchy -- the top cell plus
  every sub-circuit definition it instantiates.
* each sub-circuit also gets its own single-``.subckt`` file, so a testbench
  can target one half of the block without dragging in the rest.

The export is deterministic: ``klt netlist`` is invoked with
``--relative-paths --no-provenance-header`` (:data:`KLT_FLAGS`), so the
``sch_path``/``sym_path`` comments it writes are repo-relative and no
toolchain-naming provenance line is written, and the same sources produce
byte-identical netlists from any checkout. ``--check`` re-runs the export into a
temporary directory and diffs it against what is committed; it fails if the
committed netlists are stale, if the export is not reproducible, or if a
pinout/port-order invariant is broken.

Ported from gf180-temp-por/design/netlist.py (issue #6) with deliberate
scope cuts, kept inline here rather than factored into shared modules, so
this issue's scope stays schematic entry rather than simulation/layout
infrastructure:

* **The xschem run is delegated to** ``klt netlist`` (headless flags forced,
  bounded by ``--timeout-s``). The PDK pin stays enforced *here*, before
  ``klt`` is called: :func:`find_pdk` refuses a tree whose revision is not
  ``sim/pdk.json``'s pin (``sim/bin/test_pdk_pin.py`` asserts this) and hands
  the resolved PDK to ``klt netlist --pdk-root/--pdk``. The resolution itself
  is **not** reimplemented here -- :func:`find_pdk` is a thin wrapper over
  ``sim/bin/corner-run.py``'s ``load_pin``/``resolve_pdk``/
  ``pdk_mismatch_message``, the same resolver every recorded run under
  ``sim/`` goes through, so ``sim/pdk.json``'s ``default_pdk_root`` and
  ``variant`` govern the netlist export too (issue #292). That now holds
  for the refusal *text* too: ``pdk_mismatch_message`` has exactly one
  definition repo-wide (issue #338 routed the last two sim runners
  through it), so every pin refusal names the resolved tree
  (``pdk.dir``) rather than the ``variant``, which is ``sky130A`` on
  every install.
 * **The normalization is delegated too**: instead of post-processing klt's
   output locally (the ``normalize()`` issue #295 added), the export passes
   ``--relative-paths --no-provenance-header`` and keeps only its two-line
   header plus a single final newline (issue #504). That makes the committed
   bytes depend on the klt build, so :func:`require_klt` refuses anything
   below :data:`KLT_MIN_VERSION` -- the release that introduced both flags --
   before netlisting anything.
* **The ratified-port-list assertion** uses a small inlined SPICE
  ``.subckt`` port-list parser (:func:`subckt_ports`) instead of importing
  ``layout/lvs_reference.py``, which also does not exist yet in this repo
  (layout/DRC/LVS is explicitly out of scope for issue #6). The parser
  itself is a straight port of ``lvs_reference.py``'s own
  ``logical_lines``/``subckt_ports`` (gf180-temp-por, stdlib-only, no PDK
  dependency). It stays inlined: this repo's layout/LVS flow landed through
  ``klt`` (per-cell ``layout/<cell>/lvs.json`` records) rather than through a
  standalone LVS-reference module, so there is no such module here to import.

``temp_por_top.sch`` is always present in this repo, so the top-level and
cross-cell invariants in :func:`check_invariants` run unconditionally on
every ``--check``/default run -- alongside the reproducibility/staleness
check and the per-cell symbol-pins-match-schematic-ports check, which run
for every committed cell.
"""

from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DESIGN_DIR = Path(__file__).resolve().parent
REPO_ROOT = DESIGN_DIR.parent
NETLIST_DIR = DESIGN_DIR / "netlist"
XSCHEMRC = DESIGN_DIR / "xschemrc"

TOP_CELL = "temp_por_top"

# The ratified top-level pinout, in netlist port order, once temp_por_top
# exists (issue #10). Sourced from spec/porting-plan.md Sec2.8's
# reconciliation and this repo's own decision records; changing it here is
# not enough -- change the decision record first.
#   VDD, VSS  DR-001 (sky130 5V I/O-class supply pair, 3.3 V nominal)
#   PTAT/CTAT DR-002 (analog-only wave 1, both pads -- architecture carryover)
#   RESETn    DR-002 (active-low, push-pull -- architecture carryover)
RATIFIED_TOP_PORTS = ["VDD", "VSS", "PTAT", "CTAT", "RESETn"]

SYM_PIN_RE = re.compile(r"^B\s+\d+\s+\S+\s+\S+\s+\S+\s+\S+\s*\{(.*)\}\s*$")
SCH_PIN_RE = re.compile(r"^C\s+\{devices/(i|o|io)pin\.sym\}\s+.*?\{(.*)\}\s*$")

# ``klt netlist`` options that make the written netlist machine-independent, so
# the same sources netlist byte-identically from any checkout (issue #504,
# which replaced the local normalize() of #295 with the tool's own support):
#   --relative-paths         '** sch_path:'/'** sym_path:' comments relative to
#                            the repository root, not absolute
#   --no-provenance-header   omit the '** klt-netlist-inputs:' line, whose
#                            content names the installed xschem version and
#                            would pin design/netlist/*.spice to one toolchain
# (--canonical-wrap is deliberately absent: it re-folds every '+'
# continuation card, which would change the committed netlists.)
KLT_FLAGS = ("--relative-paths", "--no-provenance-header")

# Both flags landed in the klayout-tools 0.9.2 release, and the committed bytes
# now depend on them: :func:`require_klt` refuses an older build before
# netlisting anything. (A ``0.9.2.devN`` build predates the tag and can lack
# ``--no-provenance-header``, so the floor is the release, not its number.)
KLT_MIN_VERSION = "0.9.2"
KLT_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)([^+]*)(?:\+.*)?$")

# -- inlined SPICE .subckt parsing (see module docstring: ported from
# gf180-temp-por/layout/lvs_reference.py's logical_lines/subckt_ports,
# stdlib-only, no PDK dependency) --------------------------------------
SUBCKT_RE = re.compile(r"^\.subckt\s+(\S+)\s+(.*)$", re.IGNORECASE)


class ExportError(RuntimeError):
    pass


class PdkNotFound(RuntimeError):
    pass


def corner_run():
    """``sim/bin/corner-run.py`` -- this repo's one PDK-pin resolver -- loaded lazily.

    Loaded on the first :func:`find_pdk` call rather than imported at module
    scope so ``design/check_committed_netlists.py``, the CI-runnable PDK-free
    importer of this module, keeps working without pulling the sim harness in
    just to run the pinout invariants over the committed netlists.

    ``load_corner_run()`` itself guarantees one copy per process (issue #304),
    so repeated calls return the same module -- and therefore the same ``Pdk``
    class the rest of the harness resolves against.
    """
    sim_bin = str(REPO_ROOT / "sim" / "bin")
    if sim_bin not in sys.path:
        sys.path.insert(0, sim_bin)
    try:
        import sim_common  # noqa: E402  (deliberately lazy -- see above)

        return sim_common.load_corner_run()
    except (ImportError, OSError, RuntimeError) as exc:
        raise PdkNotFound(
            f"cannot load the shared PDK resolver {sim_bin}/corner-run.py: {exc}"
        ) from exc


def find_pdk():
    """Resolve the sky130 PDK and require it to be sim/pdk.json's pinned revision.

    A thin wrapper over the shared resolver (``corner-run.py``'s
    ``load_pin``/``resolve_pdk``/``pdk_mismatch_message``) so the netlist
    export and every recorded run under ``sim/`` resolve the *same* tree:
    ``$PDK_ROOT``/``$PDK``, else ``sim/pdk.json``'s own ``default_pdk_root``/
    ``variant``. No other install location is searched.

    Returns ``corner-run.py``'s ``Pdk`` (``.root``, ``.variant``, ``.dir``,
    ``.installed_commit``, ``.lib_file``). Raises :class:`PdkNotFound` -- here,
    before ``klt netlist`` is ever invoked -- when the tree is missing,
    incomplete, or not the pin.
    """
    cr = corner_run()
    try:
        pin = cr.load_pin()
        pdk = cr.resolve_pdk(pin)
    except (cr.HarnessError, OSError, ValueError) as exc:
        raise PdkNotFound(str(exc)) from exc
    if not pdk.matches_pin:
        raise PdkNotFound(cr.pdk_mismatch_message(pdk, pin))
    return pdk


def logical_lines(text: str) -> list[str]:
    """Join SPICE ``+`` continuations; drop comments and blanks."""
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("*"):
            continue
        if line.lstrip().startswith("+"):
            if not out:
                raise ExportError("continuation line with nothing to continue")
            out[-1] = f"{out[-1]} {line.lstrip()[1:].strip()}"
        else:
            out.append(line.strip())
    return out


def subckt_ports(netlist: str, cell: str) -> list[str]:
    """The formal port list of ``.subckt <cell> ...`` in ``netlist``."""
    for line in logical_lines(netlist):
        match = SUBCKT_RE.match(line)
        if match and match.group(1) == cell:
            return match.group(2).split()
    raise ExportError(f".subckt {cell} not found in its own netlist")


# -- cell discovery / export ---------------------------------------------


def cells() -> list[str]:
    """All cells in design/, top level first (if it exists) then alphabetical."""
    names = sorted(p.stem for p in DESIGN_DIR.glob("*.sch"))
    if not names:
        raise ExportError(f"no *.sch files in {DESIGN_DIR}")
    if TOP_CELL in names:
        return [TOP_CELL] + [n for n in names if n != TOP_CELL]
    return names


def klt_meets_minimum(version: str) -> bool:
    """True when ``version`` (``klt --version`` minus its ``klt `` prefix) is
    the :data:`KLT_MIN_VERSION` release or a later one.

    Release numbers compare numerically. A pre-release of the minimum itself
    (``0.9.2.dev111``, which predates the 0.9.2 tag and lacks
    ``--no-provenance-header``) is *below* it; a dev build of a later release
    (``0.9.3.dev7154``) is above it. ``+local`` build metadata is ignored, as
    in PEP 440, and anything unparsable does not meet the floor.
    """
    match = KLT_VERSION_RE.match(version.strip())
    if not match:
        return False
    release = tuple(int(match.group(i)) for i in (1, 2, 3))
    minimum = tuple(int(part) for part in KLT_MIN_VERSION.split("."))
    if release != minimum:
        return release > minimum
    return match.group(4) == ""


def require_klt() -> None:
    """Refuse, before anything is netlisted, a ``klt`` below :data:`KLT_MIN_VERSION`.

    Raises :class:`ExportError` when ``klt`` is missing from ``PATH`` or too
    old to honour :data:`KLT_FLAGS` -- an older build would otherwise fail on
    the unknown flags, or write absolute paths and a provenance line that
    nothing strips any more.
    """
    try:
        proc = subprocess.run(["klt", "--version"], capture_output=True, text=True)
    except FileNotFoundError:
        raise ExportError("`klt` not found on PATH (klayout-tools provides `klt netlist`)")
    version = proc.stdout.strip().removeprefix("klt ") if proc.returncode == 0 else ""
    if not klt_meets_minimum(version):
        raise ExportError(
            f"klt {version or '<unknown>'} on PATH predates klayout-tools "
            f"{KLT_MIN_VERSION}, which design/netlist.py needs for "
            f"{' '.join(KLT_FLAGS)}; install the pinned release with "
            f'pip install "klayout-tools=={KLT_MIN_VERSION}"'
        )


def export_cell(cell: str, outdir: Path, pdk) -> str:
    """Netlist one cell with ``klt netlist`` and return klt's text behind the
    repository header.

    ``pdk`` is a :func:`find_pdk` result (``corner-run.py``'s ``Pdk``). klt
    writes the machine-independent body itself (:data:`KLT_FLAGS`); all that
    is left here is to prepend the header and end the file with one newline --
    xschem closes the hierarchical ``temp_por_top`` export with a blank line.
    """
    sch = DESIGN_DIR / f"{cell}.sch"
    if not sch.is_file():
        raise ExportError(f"no such cell: {sch}")
    produced = outdir / f"{cell}.spice"
    cmd = [
        "klt", "netlist", str(sch),
        "-o", str(produced),
        "--rcfile", str(XSCHEMRC),
        "--pdk-root", str(pdk.root),
        "--pdk", pdk.variant,
        *KLT_FLAGS,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise ExportError("`klt` not found on PATH (klayout-tools provides `klt netlist`)")
    if proc.returncode != 0 or not produced.is_file():
        raise ExportError(
            f"klt netlist failed for {cell} (exit {proc.returncode})\n"
            f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
        )
    text = produced.read_text().rstrip("\n") + "\n"
    header = (
        f"* {cell} -- generated by design/netlist.py from design/{cell}.sch\n"
        f"* Do not edit: edit the schematic and re-run the export.\n"
    )
    return header + text


def symbol_pins(cell: str) -> list[str] | None:
    """Pin names, in order, from design/<cell>.sym (None if there is no symbol)."""
    sym = DESIGN_DIR / f"{cell}.sym"
    if not sym.is_file():
        return None
    pins: list[str] = []
    for line in sym.read_text().splitlines():
        match = SYM_PIN_RE.match(line)
        if not match:
            continue
        attrs = match.group(1)
        name = re.search(r"\bname=(\S+)", attrs)
        if name:
            pins.append(name.group(1))
    return pins


def schematic_ports(cell: str) -> list[str]:
    """Port names, in order, from the ipin/opin/iopin instances in <cell>.sch."""
    ports: list[str] = []
    for line in (DESIGN_DIR / f"{cell}.sch").read_text().splitlines():
        match = SCH_PIN_RE.match(line)
        if not match:
            continue
        lab = re.search(r"\blab=(\S+)", match.group(2))
        if lab:
            ports.append(lab.group(1))
    return ports


def instance_lines(netlist: str, cell: str) -> list[list[str]]:
    """Instance lines of `cell` inside the top-level .subckt block."""
    found = []
    for line in netlist.splitlines():
        tokens = line.split()
        if len(tokens) >= 2 and tokens[0].lower().startswith("x") and tokens[-1] == cell:
            found.append(tokens)
    return found


def check_invariants(netlists: dict[str, str]) -> list[str]:
    """Pinout / port-order invariants. Returns a list of failure messages."""
    failures: list[str] = []

    if TOP_CELL in netlists:
        top_ports = subckt_ports(netlists[TOP_CELL], TOP_CELL)
        if top_ports != RATIFIED_TOP_PORTS:
            failures.append(
                f"top-level pinout drifted from the ratified interface:\n"
                f"    expected: {RATIFIED_TOP_PORTS}\n"
                f"    netlist:  {top_ports}\n"
                f"  (DR-001 supply pair, DR-002 PTAT/CTAT/RESETn architecture"
                f" carryover)"
            )
    # else: no temp_por_top yet (issue #10) -- nothing to assert the
    # ratified pinout against.

    for cell, netlist in netlists.items():
        ports = subckt_ports(netlist, cell)
        pins = symbol_pins(cell)
        if pins is None:
            failures.append(f"{cell}: no design/{cell}.sym -- cell is not instantiable")
            continue
        # xschem takes the .subckt port list from the *symbol* when one exists,
        # so a symbol whose pins have drifted from the schematic's own pins
        # silently drops or renames a port on every instantiation. Compare the
        # two sources directly rather than trusting the netlist alone.
        sch_pins = schematic_ports(cell)
        if pins != sch_pins:
            failures.append(
                f"{cell}: symbol pins and schematic ports disagree.\n"
                f"    {cell}.sym:  {pins}\n"
                f"    {cell}.sch:  {sch_pins}\n"
                f"  xschem netlists the ports from the symbol, so this silently\n"
                f"  miswires or drops a port on every instantiation of the cell."
            )
        if pins != ports:
            failures.append(
                f"{cell}: symbol pin order does not match the exported .subckt.\n"
                f"    {cell}.sym:  {pins}\n"
                f"    .subckt:    {ports}"
            )

    if TOP_CELL in netlists:
        top = netlists[TOP_CELL]
        for cell in netlists:
            if cell == TOP_CELL:
                continue
            instances = instance_lines(top, cell)
            if not instances:
                failures.append(f"{cell}: not instantiated in {TOP_CELL}")
                continue
            width = len(subckt_ports(netlists[cell], cell))
            for tokens in instances:
                nets = tokens[1:-1]
                if len(nets) != width:
                    failures.append(
                        f"{TOP_CELL}: instance {tokens[0]} of {cell} connects "
                        f"{len(nets)} nets, but {cell} has {width} ports"
                    )
    return failures


def run(check: bool, only: str | None, verbose: bool) -> int:
    require_klt()  # the committed bytes depend on KLT_FLAGS: refuse an older klt
    pdk = find_pdk()  # refuse a PDK tree that is not the sim/pdk.json pin
    wanted = [only] if only else cells()
    netlists: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="sky130-temp-por-netlist-") as tmp:
        outdir = Path(tmp)
        for cell in wanted:
            netlists[cell] = export_cell(cell, outdir, pdk)
            if verbose:
                print(f"  netlisted {cell}")

    status = 0
    if only:
        # A single-cell run cannot evaluate the cross-cell invariants.
        failures: list[str] = []
    else:
        failures = check_invariants(netlists)

    if check:
        for cell, text in netlists.items():
            committed = NETLIST_DIR / f"{cell}.spice"
            if not committed.is_file():
                failures.append(f"{committed.relative_to(REPO_ROOT)} is missing")
                continue
            have = committed.read_text()
            if have != text:
                diff = "\n".join(
                    difflib.unified_diff(
                        have.splitlines(),
                        text.splitlines(),
                        fromfile=f"committed/{cell}.spice",
                        tofile=f"regenerated/{cell}.spice",
                        lineterm="",
                    )
                )
                failures.append(
                    f"{cell}: committed netlist is stale or the export is not "
                    f"reproducible:\n{diff}"
                )
    else:
        NETLIST_DIR.mkdir(exist_ok=True)
        for cell, text in netlists.items():
            target = NETLIST_DIR / f"{cell}.spice"
            target.write_text(text)
            print(f"wrote {target.relative_to(REPO_ROOT)}")

    if failures:
        print("\nFAIL:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        status = 1
    elif check:
        print(f"OK: {len(netlists)} netlist(s) reproduce byte-for-byte and the "
              f"pinout invariants hold.")
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export ngspice netlists from design/*.sch via klt netlist.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not write; verify the committed netlists are current and the "
             "pinout invariants hold",
    )
    parser.add_argument(
        "--cell",
        help="export a single cell (skips the cross-cell invariant checks)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run(check=args.check, only=args.cell, verbose=args.verbose)
    except PdkNotFound as exc:
        print(f"design/netlist.py: {exc}", file=sys.stderr)
        return 2
    except ExportError as exc:
        print(f"design/netlist.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
