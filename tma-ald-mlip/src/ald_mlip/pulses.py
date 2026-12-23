"""Effective ligand-exchange events on a +z oxide surface. Distances in Å."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np
from ase import Atoms
from ase.geometry import find_mic
from ase.neighborlist import neighbor_list

from .opening import candidates, try_open
from .process import SiteFilter
from .slab import fixed, validate_slab

UP = np.array([0.0, 0.0, 1.0])
BONDS = {
    ("O", "H"): 1.23,
    ("C", "H"): 1.30,
    ("Al", "C"): 2.36,
    ("Al", "O"): 2.35,
    ("Si", "O"): 2.05,
    ("Si", "C"): 2.10,
}
GAS = {
    "TMA": Counter(Al=1, C=3, H=9),
    "H2O": Counter(H=2, O=1),
    "CH4": Counter(C=1, H=4),
}


def validate(a):
    validate_slab(a)
    if not set(a.symbols) <= {"Al", "Si", "O", "H", "C"} or not set(a.symbols) & {
        "Al",
        "Si",
    }:
        raise ValueError(
            "Expected an Al/Si oxide slab with O/H and optional methyl groups"
        )


@dataclass
class Inventory:
    """Chemical assignments before geometric or FixAtoms filtering."""

    oh: dict
    methyl: dict
    silicon_methyl: dict
    bridges: dict
    near: dict
    locked: set


def inventory(a):
    near = defaultdict(lambda: defaultdict(set))
    owner = {}
    ii, jj, dd = neighbor_list("ijd", a, BONDS)
    for i, j, d in zip(ii.tolist(), jj.tolist(), dd.tolist()):
        if a.symbols[i] == "H":
            owner[i] = min(owner.get(i, (np.inf, -1)), (d, j))
        elif a.symbols[j] != "H":
            near[i][a.symbols[j]].add(j)
    for h, (_, j) in owner.items():
        near[j]["H"].add(h)
    oh, me, si, bridges = {}, {}, {}, {}
    for i, n in sorted(near.items()):
        if a.symbols[i] == "O" and len(n["H"]) == 1 and (n["Al"] or n["Si"]):
            oh[i] = next(iter(n["H"]))
        if a.symbols[i] != "C" or len(n["H"]) != 3:
            continue
        anchors = sorted(
            n["Al"] | n["Si"], key=lambda j: (a.get_distance(i, j, mic=True), j)
        )
        if not anchors:
            continue
        # Preserve all contacts, but hydrolyse a ligand only once.
        target = si if a.symbols[anchors[0]] == "Si" else me
        target[i] = (anchors[0], sorted(n["H"]))
        if len(n["Al"]) >= 2:
            bridges[i] = tuple(j for j in anchors if j in n["Al"])
    return Inventory(oh, me, si, bridges, near, fixed(a))


def open_above(a, i, ignore, radius):
    """Periodic vertical clearance from a site, excluding its own ligand H."""
    delta = a.positions - a.positions[i]
    mask = delta[:, 2] > 0.45
    mask[list(ignore)] = False
    if not mask.any():
        return True
    above = delta[mask]
    above[:, 2] = 0
    return bool(find_mic(above, a.cell, a.pbc)[1].min() >= radius)


def mobile(a, inv, depth=0.0, radius=1.1):
    # A positive explicit depth selects the legacy global window.
    # Infinity is the complete mobile inventory for internal reactions.
    floor = a.positions[np.isin(a.numbers, [13, 14]), 2].max() - depth

    def eligible(i, hs):
        if i in inv.locked or inv.locked.intersection(hs):
            return False
        if depth > 0:
            return a.positions[i, 2] >= floor
        return open_above(a, i, hs, radius)

    oh = {o: h for o, h in inv.oh.items() if eligible(o, [h])}
    me = {c: v for c, v in inv.methyl.items() if eligible(c, v[1])}
    return oh, me


def sites(a, depth=0.0, radius=1.1):
    return mobile(a, inventory(a), depth, radius)


def unit(v):
    return v / np.linalg.norm(v)


def ring(axis, angle):
    u = unit(np.cross(axis, np.eye(3)[np.argmin(abs(axis))]))
    return np.cos(angle) * u + np.sin(angle) * np.cross(axis, u)


def methyl(al, axis, phi, length=1.96):
    c = al + length * axis
    return [c] + [
        c + 1.09 * (axis / 3 + np.sqrt(8) / 3 * ring(axis, phi + 2 * np.pi * k / 3))
        for k in range(3)
    ]


def fragment(a, kind, ids, sites_map, phi):
    """Place only the retained fragment. Gas molecules are counted separately."""
    i = ids[0]
    if kind == "H2O":
        al, _ = sites_map[i]
        axis = unit(a.get_distance(al, i, vector=True, mic=True))
        o = a.positions[al] + 1.82 * axis
        h = o + 0.98 * (0.42 * axis + np.sqrt(1 - 0.42**2) * ring(axis, phi))
        return Atoms("OH", [o, h])
    if len(ids) == 2:
        v = a.get_distance(i, ids[1], vector=True, mic=True)
        e = unit(v)
        out = unit(UP - e * e[2])
        side = np.cross(e, out)
        axis = np.cos(phi * 0.18) * out + np.sin(phi * 0.18) * side
        al = a.positions[i] + v / 2 + np.sqrt(1.82**2 - v @ v / 4) * axis
        return Atoms("AlCH3", [al] + methyl(al, axis, phi))
    axis = unit(UP * 1.6 + unit(a.get_distance(i, sites_map[i], vector=True, mic=True)))
    al = a.positions[i] + 1.82 * axis
    coords = [al]
    for sign in (1, -1):
        coords += methyl(al, 0.5 * axis + sign * np.sqrt(0.75) * ring(axis, phi), phi)
    return Atoms("AlCH3CH3", coords)


def fits(surface, frag, probe, scale):
    # Incident +z line-of-sight probe from the first retained atom.
    delta = surface.positions - frag.positions[0]
    above = delta[delta[:, 2] > 0.45]
    if probe > 0 and len(above):
        above[:, 2] = 0
        if find_mic(above, surface.cell, surface.pbc)[1].min() < probe:
            return False
    # Cross-fragment distances, including images of the nonorthogonal surface.
    radii = {1: 0.77, 6: 1.46, 8: 1.12, 13: 1.15, 14: 1.15}
    limit = (
        np.add.outer(
            [radii[i] for i in frag.numbers], [radii[i] for i in surface.numbers]
        )
        * scale
    )
    if frag.symbols[0] == "Al":
        limit[0, surface.numbers == 8] = 1.65
    else:
        limit[0, surface.numbers == 13] = 1.65
    vec = frag.positions[:, None, :] - surface.positions
    relevant = abs(vec[:, :, 2]) < limit
    return not relevant.any() or bool(
        np.all(find_mic(vec[relevant], surface.cell, surface.pbc)[1] >= limit[relevant])
    )


@dataclass(frozen=True)
class Rules:
    depth: float = 0.0
    site_probe: float = 1.1
    exchange_weight: float = 1.0
    exchange_reach: float = 3.6
    bridge_opening: float = 0.0
    pair_weight: float = 0.5
    trials: int = 12
    scale: float = 0.88
    tma_probe: float = 2.1
    water_probe: float = 1.1


def balanced(before, after, kind, n, methane):
    left = Counter(before.symbols)
    right = Counter(after.symbols)
    for gas, k, total in [(kind, n, left), ("CH4", methane, right)]:
        total.update({s: k * v for s, v in GAS[gas].items()})
    if left != right:
        raise RuntimeError(f"Element imbalance: {left} vs {right}")


def close_pairs(a, mapping, cutoff):
    ids = sorted(mapping)
    if len(ids) < 2:
        return []
    ii, jj = neighbor_list("ij", a[ids], cutoff)
    return sorted({(ids[i], ids[j]) for i, j in zip(ii, jj) if i < j})


def sweep(a, kind, rules, rng, budget=None, *, allow: SiteFilter | None = None):
    """One randomized pass. IDs refer to input order until compacted at return."""
    oh, me = sites(a, rules.depth, rules.site_probe)
    group = oh if kind == "TMA" else me
    tasks = [(i,) for i in group]
    rng.shuffle(tasks)
    if kind == "TMA" and rules.pair_weight > 0:
        pairs = []
        for i, j in close_pairs(a, oh, 3.35):
            if abs(a.positions[i, 2] - a.positions[j, 2]) > 1.5:
                continue
            if (
                2.3 <= a.get_distance(i, j, mic=True) <= 3.35
                and rng.random() < rules.pair_weight
            ):
                pairs.append((i, j))
        rng.shuffle(pairs)
        tasks = pairs + tasks
    b = a.copy()
    deleted = set()
    events = []
    blocked = excluded = 0
    for ids in tasks:
        if budget is not None and len(events) >= budget:
            break
        if kind == "TMA":
            remove = {oh[i] for i in ids}
            probe = rules.tma_probe
        else:
            i = ids[0]
            remove = {i, *me[i][1]}
            probe = rules.water_probe
        if remove & deleted:
            continue
        if allow is not None and not allow(a, ids):
            excluded += 1
            continue
        keep = np.ones(len(b), bool)
        keep[list(deleted | remove)] = False
        surface = b[keep]
        for phi in rng.uniform(-np.pi, np.pi, rules.trials):
            frag = fragment(a, kind, ids, group, phi)
            if fits(surface, frag, probe, rules.scale):
                b.extend(frag)
                deleted.update(remove)
                events.append(
                    {
                        "sites": list(ids),
                        "phi_rad": float(phi),
                        "ch4": len(ids),
                        "path": (
                            "hydrolysis"
                            if kind == "H2O"
                            else "direct_pair"
                            if len(ids) == 2
                            else "single"
                        ),
                    }
                )
                break
        else:
            blocked += 1
    dry = []
    if kind == "TMA" and rules.bridge_opening > 0:
        dry = list(candidates(a, inventory(a), rules.site_probe, open_above))
        rng.shuffle(dry)
        used = set()
        for o, x, y in dry:
            if budget is not None and len(events) >= budget:
                break
            if {x, y} & used or rng.random() >= rules.bridge_opening:
                continue
            if allow is not None and not allow(a, (o,)):
                excluded += 1
                continue
            # Keep atom IDs stable until the common deletion below.
            live = np.ones(len(b), bool)
            live[list(deleted)] = False
            mapping = np.cumsum(live) - 1
            surface = b[live]
            for k, phi in enumerate(rng.uniform(-np.pi, np.pi, rules.trials)):
                ids = (o, x, y) if k % 2 == 0 else (o, y, x)
                trial = try_open(
                    surface, mapping[list(ids)], phi, rules.scale, rules.tma_probe
                )
                if trial is None:
                    continue
                pos, frag = trial
                al = len(b)
                b.positions[o] = pos
                b.extend(frag)
                used.update((x, y))
                product = [*ids, al, al + 9]
                events.append(
                    {
                        "path": "opening",
                        "sites": list(ids),
                        "ch4": 0,
                        "product_indices": [
                            i - sum(j < i for j in deleted) for i in product
                        ],
                        "phi_rad": float(phi),
                    }
                )
                break
            else:
                blocked += 1
    if deleted:
        del b[sorted(deleted)]
    methane = sum(e["ch4"] for e in events)
    balanced(a, b, kind, len(events), methane)
    return b, {
        "sites_before": len(group) + len(dry),
        "blocked": blocked,
        **({"excluded": excluded} if allow is not None else {}),
        "events": events,
        "ch4": methane,
    }


def condense(a, rules, rng, weight, *, allow: SiteFilter | None = None):
    """Optional terminal Al–OH pair -> Al–O–Al + H2O. One pass, no rates."""
    oh, _ = sites(a, np.inf)
    anchors = defaultdict(set)
    ii, jj = neighbor_list("ij", a, {("O", "Al"): 2.35, ("O", "Si"): 2.05})
    for i, j in zip(ii.tolist(), jj.tolist()):
        if i in oh:
            anchors[i].add(j)
    terminal = {i: next(iter(js)) for i, js in anchors.items() if len(js) == 1}
    pairs = close_pairs(a, terminal, 3.3)
    rng.shuffle(pairs)
    b = a.copy()
    deleted, used, events = set(), set(), []
    for i, j in pairs:
        x, y = terminal[i], terminal[j]
        if x == y or {x, y} & used or a.symbols[x] != "Al" or a.symbols[y] != "Al":
            continue
        if allow is not None and not allow(a, (i, j)):
            continue
        v = a.get_distance(x, y, vector=True, mic=True)
        if not 2.7 <= np.linalg.norm(v) <= 3.5 or rng.random() >= weight:
            continue
        # Project the old hydroxyl midpoint onto the circle of Al-O solutions.
        u = unit(v)
        bisector = (
            a.get_distance(x, i, vector=True, mic=True)
            + a.get_distance(y, j, vector=True, mic=True)
        ) / 2
        radial = bisector - u * (bisector @ u)
        if np.linalg.norm(radial) < 0.1:
            continue
        point = a.positions[x] + v / 2 + unit(radial) * np.sqrt(1.82**2 - v @ v / 4)
        bridge = Atoms("O", [point])
        remove = {i, j, oh[i], oh[j]}
        keep = np.ones(len(b), bool)
        keep[list(deleted | remove)] = False
        if fits(b[keep], bridge, 0, rules.scale):
            b.extend(bridge)
            deleted.update(remove)
            used.update([x, y])
            events.append({"sites": [i, j], "Al": [x, y]})
    if deleted:
        del b[sorted(deleted)]
    balanced(b, a, "H2O", len(events), 0)
    return b, events
