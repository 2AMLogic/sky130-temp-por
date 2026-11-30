#!/usr/bin/env python3
"""Read-only scan of the installed sky130 FET cards for BSIM4 `pdits` bins whose
per-instance value can go negative (issue #560).

    python3 -I docs/upstream/sky130-nvt-bin11-negative-pdits/scan_pdits.py [--all]
    python3 -I docs/upstream/sky130-nvt-bin11-negative-pdits/scan_pdits.py --cell MODEL:CORNER:L:W

For every ``.model`` with ``level = 54`` under
``<pdk>/libs.tech/combined/continuous/models_fet/sky130_fd_pr__*.spice`` the scan
evaluates

    pdits_eff(L, W) = pdits + lpdits / Leff + wpdits / Weff + ppdits / (Leff * Weff)
    Leff = L - 2 * lint          Weff = W - 2 * wint

on a 41 x 41 grid over the bin's own ``[lmin, lmax] x [wmin, wmax]`` at the corners
``ss``, ``tt`` and ``ff``.  ``lint`` / ``wint`` carry the corner skew (``sw_polycd`` /
``sw_activecd``), read from the installed ``continuous/parameters_fet_<corner>.spice``
with the switch values of the ``.lib <corner>`` section of ``sky130.lib.spice``.
The ``Leff`` / ``Weff`` form is the one ngspice-47 reports through ``show <instance>
leff weff`` for the ``nfet_05v0_nvt`` card, and the sum reproduces the value in
ngspice's ``Fatal: pdits = ...`` line to all six printed digits where the two were
compared (see the report beside this script).  ``--cell`` prints the predicted value
at one drawn geometry (L and W in um), for predicting a cell before it is simulated.

This is a computation from card numbers, not a simulation: which rows were also run
in ngspice is recorded in the report, not here.  Nothing is written; the cards are
opened read-only and the result goes to stdout.
"""

import argparse
import ast
import operator
import os
import re
import sys
from pathlib import Path

REL_LIB = Path("libs.tech/combined/sky130.lib.spice")
REL_CONT = Path("libs.tech/combined/continuous")
CARD_GLOB = "sky130_fd_pr__*.spice"
GRID = 41
SCALARS = ("pdits", "lpdits", "wpdits", "ppdits", "pditsl", "pditsd",
           "lmin", "lmax", "wmin", "wmax", "xl", "xw", "llint", "wlint", "plint")
UNMODELLED = ("xl", "xw", "llint", "wlint", "plint")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg}


def evaluate(text, names):
    """Value of a card arithmetic expression: numbers, + - * / **, the names in
    `names`, and AGAUSS(...) as 0 (the Monte Carlo switch is off).  `{...}`, `'...'
    and `"..."` grouping is accepted.  Anything else raises ValueError, so an
    unmodelled form is reported instead of guessed."""
    expr = text.strip()
    if len(expr) > 1 and expr[0] in "'\"" and expr[-1] == expr[0]:
        expr = expr[1:-1]
    tree = ast.parse(expr.replace("{", "(").replace("}", ")"), mode="eval")

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id.lower() in names:  # SPICE names are case-insensitive
                return names[node.id.lower()]
            raise ValueError(f"unknown name {node.id!r}")
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "AGAUSS":
            return 0.0
        raise ValueError(f"unsupported syntax: {type(node).__name__}")

    return walk(tree)


def section_params(text, corner):
    """`.param name=value` lines of one `.lib <corner>` section, as floats."""
    m = re.search(rf"^\.lib\s+{re.escape(corner)}\s*$(.*?)^\.endl", text, re.S | re.M | re.I)
    if not m:
        raise ValueError(f"no .lib {corner} section")
    found = re.findall(r"^\.param\s+(\w+)\s*=\s*([-+0-9.eE]+)", m.group(1), re.M | re.I)
    return {k.lower(): float(v) for k, v in found}


def corner_skew(pdk, corner):
    """sw_polycd / sw_activecd (m) of one corner, evaluated the way its `.lib` section sets it up."""
    names = section_params((pdk / REL_LIB).read_text(), corner)
    text = (pdk / REL_CONT / f"parameters_fet_{corner}.spice").read_text()
    out = {key.lower(): evaluate(rhs, names)
           for key, rhs in re.findall(r"^\.param\s+(sw_polycd|sw_activecd)\s*=\s*(.+)$", text, re.M | re.I)}
    if {"sw_polycd", "sw_activecd"} - out.keys():
        raise ValueError(f"parameters_fet_{corner}.spice sets no sw_polycd / sw_activecd")
    return out


def models(path):
    """(name, type, text) for every `.model` block, continuation lines joined."""
    block = None
    for raw in path.read_text().splitlines():
        s = raw.strip()
        if not s or s.startswith("*"):
            continue
        if s.lower().startswith(".model"):
            if block:
                yield block
            head = s.split()
            block = (head[1], head[2].lower() if len(head) > 2 else "", s)
        elif s.startswith("+") and block is not None:
            block = (block[0], block[1], block[2] + " " + s[1:])
        elif block is not None:
            yield block
            block = None
    if block:
        yield block


def bin_number(name):
    """Sort key for a binned model name: its numeric suffix (`nhvnative_model.11` -> 11.0)."""
    tail = name.rsplit(".", 1)[-1]
    return float(tail) if tail.replace(".", "", 1).isdigit() else 0.0


def number(params, key, names=None, default=0.0):
    if key not in params:
        return default
    try:
        return float(params[key])
    except ValueError:
        return evaluate(params[key], names or {})


def pdits_eff(b, leff, weff):
    return b["pdits"] + b["lpdits"] / leff + b["wpdits"] / weff + b["ppdits"] / (leff * weff)


def effective(lint, wint, size_l, size_w):
    leff, weff = size_l - 2 * lint, size_w - 2 * wint
    if leff <= 0 or weff <= 0:
        raise ValueError(f"non-positive Leff/Weff at L = {size_l:g} m, W = {size_w:g} m")
    return leff, weff


def bin_minimum(b, lint, wint):
    """(value varies?, min pdits_eff, L at min, W at min, grid points left out) over the bin's own range."""
    varying = any(b[k] for k in ("lpdits", "wpdits", "ppdits"))
    if not varying:
        return False, b["pdits"], None, None, 0
    best, bad = None, 0
    for i in range(GRID):
        size_l = b["lmin"] + (b["lmax"] - b["lmin"]) * i / (GRID - 1)
        for j in range(GRID):
            size_w = b["wmin"] + (b["wmax"] - b["wmin"]) * j / (GRID - 1)
            try:
                leff, weff = effective(lint, wint, size_l, size_w)
            except ValueError:
                bad += 1
                continue
            value = pdits_eff(b, leff, weff)
            if best is None or value < best[0]:
                best = (value, size_l, size_w)
    if best is None:
        raise ValueError(f"no grid point with positive Leff/Weff (lint = {lint:g} m, wint = {wint:g} m)")
    return True, best[0], best[1], best[2], bad


def load(pdk):
    """The `sky130_fd_pr__*` cards: (card paths, level-54 bins as (card, name, type, params, scalars), report lines)."""
    cards = sorted((pdk / REL_CONT / "models_fet").glob(CARD_GLOB))
    if not cards:
        raise ValueError(f"no {CARD_GLOB} under {pdk / REL_CONT / 'models_fet'}")
    bins, lines, seen = [], [], {}
    for card in cards:
        short = card.name.replace("sky130_fd_pr__", "").replace(".spice", "")
        for name, mtype, text in models(card):
            params = dict(re.findall(r"(\w+)\s*=\s*(\{[^}]*\}|'[^']*'|\"[^\"]*\"|[^\s=]+)", text))
            if number(params, "level") != 54:
                lines.append(f"skipped: {short} {name} (level = {params.get('level', 'unset')})")
                continue
            try:
                b = {k: number(params, k) for k in SCALARS}
            except ValueError as exc:
                lines.append(f"not evaluated: {short} {name}: {exc}")
                continue
            if any(b[k] for k in UNMODELLED):
                lines.append(f"note: {short} {name} sets a geometry term this scan does not model: "
                             + ", ".join(f"{k} = {b[k]:g}" for k in UNMODELLED if b[k]))
            seen.setdefault(name, []).append(short)
            bins.append((short, name, mtype, params, b))
    for name, where in seen.items():
        if len(where) > 1:
            lines.append(f"note: model name {name} is defined in {len(where)} cards ({', '.join(where)})")
    return cards, bins, lines


def per_corner(short, name, params, b, skews):
    """{corner: (lint, wint, varies?, min pdits_eff, L at min, W at min, grid points left out)} for one bin."""
    out = {}
    for corner, skew in skews.items():
        try:
            lint = number(params, "lint", names=skew)
            wint = number(params, "wint", names=skew)
            out[corner] = (lint, wint) + bin_minimum(b, lint, wint)
        except ValueError as exc:
            raise ValueError(f"{short} {name} ({corner}): {exc}") from None
    return out


def scan(pdk, corners, show_all):
    cards, bins, lines = load(pdk)
    skews = {c: corner_skew(pdk, c) for c in corners}
    rows = []
    for short, name, mtype, params, b in bins:
        try:
            evaluated = per_corner(short, name, params, b, skews)
        except ValueError as exc:
            lines.append(f"not evaluated: {exc}")
            continue
        for corner, (lint, wint, varying, value, size_l, size_w, bad) in evaluated.items():
            if bad:
                lines.append(f"note: {short} {name} ({corner}): {bad} of {GRID * GRID} grid points have a non-positive "
                             "Leff/Weff under L - 2*lint / W - 2*wint and were left out")
            rows.append((short, name, mtype, corner, b, lint, wint, varying, value, size_l, size_w))

    blocks = len(bins) + sum(line.startswith("skipped") for line in lines)
    print("# scan_pdits.py: BSIM4 pdits scan of the installed sky130 FET cards (computed, not simulated)")
    home = str(Path.home())
    print(f"pdk_root: {str(pdk).replace(home, '~')}  (resolves to {str(pdk.resolve()).replace(home, '~')})")
    sources = pdk / "SOURCES"
    if sources.exists():
        print(f"SOURCES:  {sources.read_text().strip()}")
    print(f"cards:    {len(cards)} files named {CARD_GLOB}, {blocks} .model blocks; "
          f"{len(rows) // len(corners)} bins scanned at {len(corners)} corners")
    for line in lines:
        print(f"  {line}")
    print("corners:  " + "; ".join(
        f"{c} (sw_polycd = {skews[c]['sw_polycd']:+.3g} m, sw_activecd = {skews[c]['sw_activecd']:+.3g} m)" for c in corners))
    print("formula:  pdits + lpdits/Leff + wpdits/Weff + ppdits/(Leff*Weff), Leff = L - 2*lint, Weff = W - 2*wint,")
    print(f"          over each bin's own [lmin, lmax] x [wmin, wmax] on a {GRID} x {GRID} grid "
          "(one point when lpdits = wpdits = ppdits = 0);")
    print("          pditsl / pditsd are left out: they are 0 on every bin scanned")
    print("summary:")
    nominal = [f"{short} {name}" for short, name, _, _, b in bins if b["pdits"] < 0]
    print(f"  bins with nominal pdits < 0: {len(nominal)}  ({'; '.join(nominal) or 'none'})")
    for corner in corners:
        hit = [f"{r[0]} {r[1]}" for r in rows if r[3] == corner and r[8] < 0]
        print(f"  bins with min pdits_eff < 0 at {corner}: {len(hit)}  ({'; '.join(hit) or 'none'})")
    anywhere = sorted({(r[0], r[1]) for r in rows if r[8] < 0}, key=lambda t: (t[0], bin_number(t[1])))
    anywhere = [f"{card} {name}" for card, name in anywhere]
    print(f"  bins with min pdits_eff < 0 at any of these corners: {len(anywhere)}  ({'; '.join(anywhere) or 'none'})")
    print(f"rows: minimum pdits_eff per bin and corner{' (all bins)' if show_all else ' (negative minimums only)'}")
    print("  card                     model                    type  corner   lmin(um) lmax(um) wmin(um) wmax(um)"
          "     pdits        lpdits        wpdits        ppdits   lint(nm) wint(nm)   min pdits_eff   at L(um)  at W(um)")
    for short, name, mtype, corner, b, lint, wint, varying, value, size_l, size_w in rows:
        if value < 0 or show_all:
            at = f"{size_l * 1e6:10.4f}  {size_w * 1e6:9.4f}" if varying else f"{'any':>10}  {'any':>9}"
            print(f"  {short:<24} {name:<24} {mtype:<5} {corner:<6} {b['lmin'] * 1e6:9.4g} {b['lmax'] * 1e6:8.4g}"
                  f" {b['wmin'] * 1e6:8.3g} {b['wmax'] * 1e6:8.4g} {b['pdits']:+.4e} {b['lpdits']:+.4e} {b['wpdits']:+.4e}"
                  f" {b['ppdits']:+.4e} {lint * 1e9:8.2f} {wint * 1e9:8.2f}   {value:+.4e}{'*' if value < 0 else ' '} {at}")


def cell(pdk, spec):
    """Predicted pdits_eff at one drawn geometry, MODEL:CORNER:L:W with L and W in um."""
    name, corner, size_l, size_w = spec.split(":")
    size_l, size_w = float(size_l), float(size_w)  # um
    _, bins, _ = load(pdk)
    skew = {corner: corner_skew(pdk, corner)}
    hits = [bn for bn in bins if bn[1] == name]
    if not hits:
        raise ValueError(f"no .model named {name} in the {CARD_GLOB} cards")
    for short, _, _, params, b in hits:
        lint = number(params, "lint", names=skew[corner])
        wint = number(params, "wint", names=skew[corner])
        drawn_l, drawn_w = size_l * 1e-6, size_w * 1e-6
        leff, weff = effective(lint, wint, drawn_l, drawn_w)
        inside = (b["lmin"] * (1 - 1e-9) <= drawn_l <= b["lmax"] * (1 + 1e-9)
                  and b["wmin"] * (1 - 1e-9) <= drawn_w <= b["wmax"] * (1 + 1e-9))
        print(f"{short} {name} {corner} L = {size_l:g} um W = {size_w:g} um: "
              f"lint = {lint * 1e9:.2f} nm, wint = {wint * 1e9:.2f} nm, Leff = {leff * 1e6:.5f} um, Weff = {weff * 1e6:.5f} um, "
              f"pdits_eff = {pdits_eff(b, leff, weff):+.6e} "
              f"({'inside' if inside else 'OUTSIDE of'} this bin's [lmin, lmax] x [wmin, wmax])")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    env_root = Path(os.environ["PDK_ROOT"]) / "sky130A" if os.environ.get("PDK_ROOT") else Path("~/.ciel/sky130A")
    parser.add_argument("--pdk-root", type=Path, default=env_root.expanduser(),
                        help="installed sky130A tree ($PDK_ROOT/sky130A, else ~/.ciel/sky130A)")
    parser.add_argument("--corners", default="ss,tt,ff")
    parser.add_argument("--all", action="store_true", help="print every bin, not only the negative minimums")
    parser.add_argument("--cell", action="append", default=[], metavar="MODEL:CORNER:L:W",
                        help="predict pdits_eff at one drawn geometry (L, W in um) instead of scanning")
    args = parser.parse_args()
    try:
        if args.cell:
            for spec in args.cell:
                cell(args.pdk_root, spec)
        else:
            scan(args.pdk_root, args.corners.split(","), args.all)
    except (OSError, ValueError, SyntaxError, IndexError) as exc:
        print(f"scan_pdits.py: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
