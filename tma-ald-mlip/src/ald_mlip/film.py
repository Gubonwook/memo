"""Diagnostics referenced to Al introduced during deposition, not the oxide slab."""

from collections import Counter, defaultdict
from itertools import combinations

import numpy as np
from ase.neighborlist import neighbor_list

from .pulses import BONDS, inventory


def components(ids, links):
    """Count connected Al clusters and nonzero winding along each in-plane axis."""
    graph = defaultdict(list)
    for x, y, shift in links:
        graph[x].append((y, np.asarray(shift)))
        graph[y].append((x, -np.asarray(shift)))
    unseen = set(ids)
    clusters = []
    while unseen:
        root = unseen.pop()
        stack = [root]
        offset = {root: np.zeros(2, dtype=int)}
        winds = np.zeros(2, dtype=bool)
        while stack:
            i = stack.pop()
            for j, delta in graph[i]:
                v = offset[i] + delta
                if j in offset:
                    winds |= v != offset[j]
                else:
                    unseen.remove(j)
                    offset[j] = v
                    stack.append(j)
        clusters.append({"size": len(offset), "wrap_xy": winds.tolist()})
    return sorted(clusters, key=lambda x: -x["size"])


def deposited(a):
    return set(np.flatnonzero(a.arrays["ald_Al"] > 0).tolist())


def summary(a, inv=None):
    film = deposited(a)
    if inv is None:
        inv = inventory(a)
    unlocked = sum(
        o not in inv.locked and h not in inv.locked for o, h in inv.oh.items()
    )
    ligands = Counter(al for al, _ in inv.methyl.values())
    area = float(np.linalg.norm(np.cross(*a.cell[:2]))) / 100
    return {
        "Al_added": len(film),
        "Al_nm2": len(film) / area,
        "DMA": sum(ligands[i] == 2 for i in film),
        "MMA": sum(ligands[i] == 1 for i in film),
        "other_Al": sum(ligands[i] not in (1, 2) for i in film),
        "CH3": len(inv.methyl),
        "bridging_CH3": len(inv.bridges),
        "C": int(np.sum(a.numbers == 6)),
        "OH": len(inv.oh),
        "OH_unlocked": unlocked,
        "OH_fixed": len(inv.oh) - unlocked,
        "H": int(np.sum(a.numbers == 1)),
        "O": int(np.sum(a.numbers == 8)),
    }


def network(a):
    """Count all O neighbours of deposited Al, but never connect via substrate cations."""
    film = deposited(a)
    neighbours = defaultdict(list)
    lengths = []
    counts = Counter()
    ii, jj, ss, dd = neighbor_list("ijSd", a, {("Al", "O"): BONDS["Al", "O"]})
    for i, j, s, d in zip(ii.tolist(), jj.tolist(), ss, dd):
        if i in film:
            counts[i] += 1
            neighbours[j].append((i, s[:2]))
            lengths.append(float(d))
    links = [
        (i, j, si - sj)
        for group in neighbours.values()
        for (i, si), (j, sj) in combinations(group, 2)
    ]
    clusters = components(film, links)
    return {
        "Al_O_cutoff_A": BONDS["Al", "O"],
        "Al_O_lengths_A": lengths,
        "Al_O_coordination_histogram": dict(Counter(counts[i] for i in film)),
        "shared_O": sum(len(group) > 1 for group in neighbours.values()),
        "Al_clusters": clusters,
        "largest_fraction": clusters[0]["size"] / len(film) if film else None,
        "Al_z_A": a.positions[sorted(film), 2].tolist(),
    }
