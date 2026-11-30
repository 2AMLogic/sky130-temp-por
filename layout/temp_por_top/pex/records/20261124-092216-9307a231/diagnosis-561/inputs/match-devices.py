#!/usr/bin/env python3
"""Match every device of the extracted netlist to its schematic counterpart.

The match is topological, not by name: the extracted netlist is flat and
names its instances X$N, so the two netlists share only connectivity plus
each device's (model, L, W). Method:

  1. Parse both netlists. On the extracted side the physical nets are
     recovered by union-find over the stub resistors (every R card except the
     substrate tie Rvsubs_dctie joins a device terminal to its net's hub;
     the real resistors are X cards). On the schematic side a multiplied X
     card (m=N) is expanded into N unit devices, which is what the layout
     draws (the MF=4 timer cap extracts as four unit caps).
  2. Colour refinement (1-WL) on the device-net bipartite graph, one shared
     colour table for both sides. A device's base colour is (model kind, L, W);
     a net's base colour is its pin name or "internal". Each round a device's
     colour becomes its previous colour plus, per terminal role, the sorted
     colours of the nets on that role, and a net's colour becomes its previous
     colour plus the sorted (device colour, role) pairs on it. Terminals that
     share a role (a MOS source and drain, a capacitor's two ends) are
     therefore interchangeable, which is what the layout gives us: the
     extractor assigns them arbitrarily. Stop when the partition stops
     changing.
  3. Pair nets of equal colour, equal count on both sides. Then pair devices
     of equal colour: a colour with one device on each side is a unique match;
     a colour with n > 1 on each side is an equivalence class whose members
     are indistinguishable by connectivity and geometry alike.
  4. Verify the device bijection is a graph isomorphism: every pair agrees,
     role by role, on its set of nets through the net bijection. Within an
     equivalence class the pairing is chosen so that this holds.

Writes a TSV (extracted instance, schematic instance, model, L, W, nrd, nrs,
class size, d/s orientation) and exits 1 if any step fails its count.
"""
import itertools
import sys
from collections import defaultdict

MODEL_KIND = {
    "sky130_fd_pr__nfet_g5v0d10v5": "nfet",
    "sky130_fd_pr__pfet_g5v0d10v5": "pfet",
    "sky130_fd_pr__nfet_05v0_nvt": "nfet_nvt",
    "sky130_fd_pr__pnp_05v5_W3p40L3p40": "pnp",
    "sky130_fd_pr__res_xhigh_po": "res",
    "sky130_fd_pr__cap_mim_m3_1": "cap",
}
MOS_KINDS = ("nfet", "pfet", "nfet_nvt")
PARASITIC_TIE = "Rvsubs_dctie"
# Terminal roles per kind. Terminals sharing a role are symmetric: the
# extracted and schematic cards may list them in either order, so the device
# colour sorts the nets on a shared role instead of trusting the index.
# A MOS source and drain are the same diffusion in the layout and the
# extractor assigns them arbitrarily; a capacitor's and a poly resistor's two
# ends likewise. Gate and body are distinct roles. The orientation each pair
# ended up with (d/s same order or swapped) is reported in the TSV.
TERMINAL_ROLES = {
    "nfet": ("ds", "g", "ds", "b"),
    "pfet": ("ds", "g", "ds", "b"),
    "nfet_nvt": ("ds", "g", "ds", "b"),
    "pnp": ("c", "b", "e"),
    "res": ("a", "a", "b"),
    "cap": ("a", "a"),
}


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def join_continuations(text):
    out = []
    for raw in text.splitlines():
        if raw.startswith("+") and out:
            out[-1] += " " + raw[1:].strip()
        else:
            out.append(raw)
    return out


def parse_params(tokens):
    params = {}
    for tok in tokens:
        if "=" in tok:
            key, val = tok.split("=", 1)
            params[key.lower()] = val
    return params


def parse_x_cards(lines):
    cards = []
    for ln in join_continuations(lines):
        s = ln.strip()
        if not s or s[0] not in "Xx" or s.startswith("*"):
            continue
        toks = s.split()
        model_idx = next(
            (i for i, t in enumerate(toks) if t.lower().startswith("sky130_fd_pr__")), None
        )
        if model_idx is None:
            sys.exit(f"no model token on X card: {s}")
        cards.append(
            dict(
                name=toks[0],
                terms=toks[1:model_idx],
                model=toks[model_idx],
                params=parse_params(toks[model_idx + 1 :]),
            )
        )
    return cards


def parse_r_cards(lines):
    cards = []
    for ln in join_continuations(lines):
        s = ln.strip()
        if s and s[0] == "R":
            toks = s.split()
            cards.append((toks[0], toks[1], toks[2]))
    return cards


def parse_subckt_pins(text):
    for ln in text.splitlines():
        u = ln.strip().upper()
        if u.startswith(".SUBCKT"):
            return ln.strip().split()[2:]
    sys.exit("no .subckt line")


def expand_multiplied(cards):
    """Expand m=N (N > 1) into N unit devices of the same terminals: `m` is
    the simulator's parallel-instance multiplier, which is what the layout
    draws as N unit devices (the MF=4 timer cap extracts as four caps)."""
    out = []
    for c in cards:
        m = int(float(c["params"].get("m", "1")))
        mult = int(float(c["params"].get("mult", "1")))
        if mult > 1 and mult != m:
            sys.exit(f"{c['name']}: mult={mult} without m={m}; not a parallel expansion")
        if m == 1:
            out.append(c)
        else:
            for k in range(m):
                cc = dict(c)
                cc["name"] = f"{c['name']}#unit{k}"
                cc["params"] = {kk: v for kk, v in c["params"].items() if kk != "m"}
                out.append(cc)
    return out


def base_colour(card):
    kind = MODEL_KIND[card["model"]]
    p = card["params"]
    if kind == "pnp":
        return (kind,)
    return (kind, float(p["l"]), float(p["w"]))


def build_graph(cards, net_of):
    """Return (nodes, nets) where nodes[i] = (name, kind, base, roles,
    [net ids], card) and nets[net id] = sorted list of (node index, role)."""
    nodes = []
    nets = defaultdict(list)
    for i, c in enumerate(cards):
        kind = MODEL_KIND[c["model"]]
        roles = TERMINAL_ROLES[kind]
        if len(roles) != len(c["terms"]):
            sys.exit(f"{c['name']}: {len(c['terms'])} terminals, expected {len(roles)}")
        net_ids = [net_of(t) for t in c["terms"]]
        nodes.append((c["name"], kind, base_colour(c), roles, net_ids, c))
        for role, n in zip(roles, net_ids):
            nets[n].append((i, role))
    return nodes, nets


def device_colour(node, net_col, dev_col):
    """(previous colour, nets per role): nets on a shared role are sorted,
    so a symmetric device's terminal order does not split the colour."""
    per_role = defaultdict(list)
    for role, n in zip(node[3], node[4]):
        per_role[role].append(net_col[n])
    return (dev_col, tuple((role, tuple(sorted(per_role[role]))) for role in sorted(per_role)))


def refine(ext_nodes, ext_nets, ext_pin, sch_nodes, sch_nets, sch_pin):
    """One shared colour table for both sides so a colour is comparable
    across them. Returns (ext_dev_col, sch_dev_col)."""
    ne, ns = len(ext_nodes), len(sch_nodes)
    ext_dev = [nd[2] for nd in ext_nodes]
    sch_dev = [nd[2] for nd in sch_nodes]
    ext_net = {k: ("pin", ext_pin[k]) if ext_pin.get(k) else ("int",) for k in ext_nets}
    sch_net = {k: ("pin", sch_pin[k]) if sch_pin.get(k) else ("int",) for k in sch_nets}
    prev = None
    for _ in range(ne + ns + 2):
        ext_new = [device_colour(nd, ext_net, ext_dev[i]) for i, nd in enumerate(ext_nodes)]
        sch_new = [device_colour(nd, sch_net, sch_dev[i]) for i, nd in enumerate(sch_nodes)]
        ext_nnew = {
            k: (ext_net[k], tuple(sorted((ext_dev[i], role) for i, role in v)))
            for k, v in ext_nets.items()
        }
        sch_nnew = {
            k: (sch_net[k], tuple(sorted((sch_dev[i], role) for i, role in v)))
            for k, v in sch_nets.items()
        }
        dev_tab, net_tab = {}, {}
        ext_dev = [dev_tab.setdefault(c, len(dev_tab)) for c in ext_new]
        sch_dev = [dev_tab.setdefault(c, len(dev_tab)) for c in sch_new]
        ext_net = {k: net_tab.setdefault(c, len(net_tab)) for k, c in ext_nnew.items()}
        sch_net = {k: net_tab.setdefault(c, len(net_tab)) for k, c in sch_nnew.items()}
        size = (len(set(ext_dev)) + len(set(sch_dev)), len(set(ext_net.values())) + len(set(sch_net.values())))
        if size == prev:
            break
        prev = size
    return ext_dev, sch_dev, ext_net, sch_net


def main(ext_path, sch_path, out_tsv):
    ext_lines = open(ext_path).read()
    sch_lines = open(sch_path).read()

    pins_e = parse_subckt_pins(ext_lines)
    pins_s = parse_subckt_pins(sch_lines)
    if pins_e != pins_s:
        sys.exit(f"pin lists differ: {pins_e} vs {pins_s}")

    ext_x = parse_x_cards(ext_lines)
    ext_r = parse_r_cards(ext_lines)
    uf = UnionFind()
    for name, a, b in ext_r:
        if name != PARASITIC_TIE:
            uf.union(a, b)
    net_of_ext = lambda node: uf.find(node)

    sch_x = expand_multiplied(parse_x_cards(sch_lines))

    ext_nodes, ext_nets = build_graph(ext_x, net_of_ext)
    sch_nodes, sch_nets = build_graph(sch_x, lambda node: node)

    pin_of_ext = {uf.find(p): p for p in pins_e}
    pin_of_sch = {p: p for p in pins_s}

    ext_dev_col, sch_dev_col, ext_net_col, sch_net_col = refine(
        ext_nodes, ext_nets, pin_of_ext, sch_nodes, sch_nets, pin_of_sch
    )

    # Step 3a: the net bijection, by net colour. Each colour must have the
    # same number of nets on both sides; a colour with one net on each side
    # is a unique correspondence. (Nets of one colour that is not unique are
    # interchangeable, and the device pairing below must still hold.)
    net_by_col_e = defaultdict(list)
    net_by_col_s = defaultdict(list)
    for k, c in ext_net_col.items():
        net_by_col_e[c].append(k)
    for k, c in sch_net_col.items():
        net_by_col_s[c].append(k)
    if set(net_by_col_e) != set(net_by_col_s):
        sys.exit(
            f"net colour sets differ: {len(set(net_by_col_e) - set(net_by_col_s))} "
            f"extracted-only, {len(set(net_by_col_s) - set(net_by_col_e))} schematic-only"
        )
    net_map, net_map_rev = {}, {}
    ambiguous_net_colours = 0
    for c in sorted(net_by_col_e):
        ke, ks = sorted(net_by_col_e[c]), sorted(net_by_col_s[c])
        if len(ke) != len(ks):
            sys.exit(f"net colour {c}: {len(ke)} extracted vs {len(ks)} schematic nets")
        if len(ke) > 1:
            ambiguous_net_colours += 1
        for a, b in zip(ke, ks):
            net_map[a], net_map_rev[b] = b, a
    ext_used = {t for nd in ext_nodes for t in nd[4]}
    sch_used = {t for nd in sch_nodes for t in nd[4]}
    if set(net_map) != ext_used or set(net_map_rev) != sch_used:
        sys.exit(
            f"net map is not a bijection: {len(ext_used)} extracted nets, "
            f"{len(sch_used)} schematic nets, {len(net_map)} mapped"
        )

    # Step 3b: devices by colour. Within a class the members share a base
    # colour; a pair is accepted when, role by role, the extracted device's
    # nets (through the net bijection) are the schematic device's nets.
    by_col_e = defaultdict(list)
    by_col_s = defaultdict(list)
    for i, c in enumerate(ext_dev_col):
        by_col_e[c].append(i)
    for i, c in enumerate(sch_dev_col):
        by_col_s[c].append(i)
    if set(by_col_e) != set(by_col_s):
        only_e = set(by_col_e) - set(by_col_s)
        only_s = set(by_col_s) - set(by_col_e)
        sys.exit(
            f"colour sets differ: {len(only_e)} extracted-only colours "
            f"({[ext_nodes[i][0] for c in only_e for i in by_col_e[c]][:8]}), "
            f"{len(only_s)} schematic-only colours "
            f"({[sch_nodes[i][0] for c in only_s for i in by_col_s[c]][:8]})"
        )

    def nets_per_role(node, mapping=None):
        per_role = defaultdict(set)
        for role, n in zip(node[3], node[4]):
            per_role[role].add(mapping[n] if mapping else n)
        return {r: frozenset(v) for r, v in per_role.items()}

    def devices_agree(a, b):
        return nets_per_role(ext_nodes[a], net_map) == nets_per_role(sch_nodes[b])

    classes = []
    for c in sorted(by_col_e, key=lambda c: ext_nodes[by_col_e[c][0]][0]):
        ie, isch = sorted(by_col_e[c]), sorted(by_col_s[c], key=lambda i: sch_nodes[i][0])
        if len(ie) != len(isch):
            sys.exit(f"colour {c}: {len(ie)} extracted vs {len(isch)} schematic devices")
        bases = {ext_nodes[i][2] for i in ie} | {sch_nodes[i][2] for i in isch}
        if len(bases) != 1:
            sys.exit(
                f"colour class {[ext_nodes[i][0] for i in ie]} mixes base colours {bases}"
            )
        classes.append((ie, isch))

    ext_to_sch = {}
    for ie, isch in classes:
        if len(ie) == 1:
            if not devices_agree(ie[0], isch[0]):
                sys.exit(
                    f"unique colour match {ext_nodes[ie[0]][0]} -> "
                    f"{sch_nodes[isch[0]][0]} disagrees on its nets"
                )
            ext_to_sch[ie[0]] = isch[0]
            continue
        for perm in itertools.permutations(isch):
            if all(devices_agree(a, b) for a, b in zip(ie, perm)):
                for a, b in zip(ie, perm):
                    ext_to_sch[a] = b
                break
        else:
            sys.exit(
                f"no consistent pairing for equivalence class "
                f"{[ext_nodes[i][0] for i in ie]}"
            )

    # Step 4: every device paired, and the bijection is a graph isomorphism:
    # each pair agrees on every terminal role, so the net map is consistent
    # with every pair.
    if len(ext_to_sch) != len(ext_nodes):
        sys.exit(f"paired {len(ext_to_sch)} of {len(ext_nodes)} devices")
    for a, b in ext_to_sch.items():
        if not devices_agree(a, b):
            sys.exit(f"{ext_nodes[a][0]} -> {sch_nodes[b][0]} disagrees on its nets")

    mos = [(i, ext_to_sch[i]) for i in range(len(ext_nodes)) if ext_nodes[i][1] in MOS_KINDS]
    n_unique = sum(1 for ie, _ in classes if len(ie) == 1 and ext_nodes[ie[0]][1] in MOS_KINDS)
    n_classes = sum(1 for ie, _ in classes if len(ie) > 1 and ext_nodes[ie[0]][1] in MOS_KINDS)
    class_of = {i: ie for ie, _ in classes for i in ie}
    orientation = defaultdict(int)

    with open(out_tsv, "w") as f:
        f.write("extracted\tschematic\tmodel\tL\tW\tnrd\tnrs\tclass_size\torientation\n")
        for ie, isc in sorted(mos, key=lambda p: int(ext_nodes[p[0]][0][2:])):
            ec, sc = ext_nodes[ie][5], sch_nodes[isc][5]
            assert ec["model"] == sc["model"], (ec["model"], sc["model"])
            assert abs(float(ec["params"]["l"]) - float(sc["params"]["l"])) < 1e-9
            assert abs(float(ec["params"]["w"]) - float(sc["params"]["w"])) < 1e-9
            ed, es = ext_nodes[ie][4][0], ext_nodes[ie][4][2]
            ed, es = net_map[ed], net_map[es]
            sd, ss = sch_nodes[isc][4][0], sch_nodes[isc][4][2]
            if sd == ss or ed == es:
                orient = "d_s_same_net"
            elif ed == sd:
                orient = "same"
            else:
                assert ed == ss and es == sd, (ec["name"], sc["name"])
                orient = "ds_swapped"
            orientation[orient] += 1
            f.write(
                f"{ec['name']}\t{sc['name']}\t{sc['model']}\t{sc['params']['l']}\t"
                f"{sc['params']['w']}\t{sc['params']['nrd']}\t{sc['params']['nrs']}\t"
                f"{len(class_of[ie])}\t{orient}\n"
            )

    # Report.
    kind_count = lambda nodes, k: sum(1 for nd in nodes if nd[1] == k)
    print(f"extracted devices: {len(ext_nodes)}  nets (terminals): {len(ext_used)}")
    print(f"schematic devices: {len(sch_nodes)}  nets (terminals): {len(sch_used)}")
    print(f"device bijection: {len(ext_to_sch)} of {len(ext_nodes)}; net bijection: {len(net_map)} of {len(ext_used)}")
    print(f"MOS matched: {len(mos)} (nfet {kind_count(ext_nodes,'nfet')}, pfet {kind_count(ext_nodes,'pfet')}, nfet_nvt {kind_count(ext_nodes,'nfet_nvt')})")
    print(f"MOS matched uniquely: {n_unique}; MOS in equivalence classes: {len(mos) - n_unique} in {n_classes} classes")
    print(f"MOS d/s orientation vs schematic: " + ", ".join(f"{k} {v}" for k, v in sorted(orientation.items())))
    print(f"net colours not unique: {ambiguous_net_colours}")
    for ie, isch in classes:
        if len(ie) > 1:
            print(f"  equivalence class size {len(ie)} ({ext_nodes[ie[0]][1]}): " + ", ".join(ext_nodes[i][0] for i in ie))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: match-devices.py <extracted.spice> <schematic.spice> <out.tsv>")
    sys.exit(main(*sys.argv[1:]))
