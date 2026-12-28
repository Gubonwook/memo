"""Random OH selection with a local, direction-independent TMA and DMA steric test."""

from functools import lru_cache

import numpy as np
from ase import Atoms
from ase.geometry import find_mic
from scipy.spatial.transform import Rotation

from .pulses import RADII, balanced, methyl, unit
from .spatial import PeriodicIndex
from .structures import build_tma

CONTACT = 2.65
BOND = 1.82
RAD = np.array([RADII.get(i, 0.0) for i in range(max(RADII) + 1)])


@lru_cache(maxsize=1)
def templates():
    # Both local +z axes are the vector from the target O to the incoming Al.
    gas = build_tma()
    tma = gas.positions - gas.positions[0] + [0.0, 0.0, CONTACT]
    al = np.array([0.0, 0.0, BOND])
    dma = [al]
    for sign in (1, -1):
        dma.extend(methyl(al, np.array([sign * np.sqrt(0.75), 0.0, 0.5]), 0.0))
    return tma, gas.numbers.copy(), np.array(dma), gas.numbers[:9].copy()


def limits(numbers, surrounding, scale):
    out = (RAD[numbers, None] + RAD[surrounding][None, :]) * scale
    out[0, surrounding == 8] = 1.65
    return out**2


def clear(pose, surroundings, threshold2):
    delta = pose[:, None, :] - surroundings
    return not np.any(np.einsum("ijk,ijk->ij", delta, delta) < threshold2)


def frames(direction, rng, n):
    """Spiral from the locally open side to the opposite hemisphere with random roll."""
    w = unit(direction)
    u = unit(np.cross(w, np.eye(3)[np.argmin(abs(w))]))
    basis = np.column_stack((u, np.cross(w, u), w))
    phase, roll = rng.uniform(0.0, 2 * np.pi, 2)
    for k in range(n):
        # The axis covers both hemispheres without a laboratory z filter.
        z = 1.0 - 2.0 * (k + rng.random()) / n
        az = phase + k * 2.39996322973
        spin = roll + k * 1.41421356237
        yield basis @ Rotation.from_euler("zyz", [spin, np.arccos(z), az]).as_matrix()


def open_direction(xyz, metal, hydrogen):
    # Bias early trials away from bonded cations and the donor H, with no
    # reference to the global slab normal. A symmetric cage has no preferred side.
    outward = -xyz[metal].sum(axis=0)
    away = -xyz[hydrogen][0]
    if np.linalg.norm(outward) > 1e-8:
        outward = unit(outward)
    v = outward + 0.55 * unit(away)
    return unit(v) if np.linalg.norm(v) > 1e-8 else unit(away)


def separated(point, centres, cell, pbc, gap):
    if not centres:
        return True
    return bool(np.all(find_mic(np.asarray(centres) - point, cell, pbc)[1] > gap))


def assemble(a, events, products, numbers):
    # All events refer to the SAME input ordering. Delete donor H atoms together.
    removed = sorted(event["H"] for event in events)
    if len(set(removed)) != len(events):
        raise ValueError("Reused OH in TMA batch")
    b = a.copy()
    del b[removed]
    first = len(b)
    for j, event in enumerate(events):
        o = event["sites"][0]
        event["product_indices"] = [
            first + j * len(numbers),
            o - int(np.searchsorted(removed, o)),
        ]
    b.extend(
        Atoms(numbers=np.tile(numbers, len(events)), positions=np.vstack(products))
    )
    balanced(a, b, "TMA", len(events), len(events))
    return b


class Search:
    """Reuse neighbourhoods across retries, invalidating on accepted events."""

    def __init__(self, a, inv, rules):
        self.a, self.rules = a, rules
        self.oh = {
            o: h
            for o, h in inv.oh.items()
            if o not in inv.locked and h not in inv.locked
        }
        self.near = inv.near
        self.tma, self.tnums, self.dma, self.dnums = templates()
        # A rotation cannot change the furthest distance from the target O.
        extent = max(np.linalg.norm(x, axis=1).max() for x in (self.tma, self.dma))
        self.bound = float(extent + max(1.65, 2 * max(RADII.values()) * rules.scale))
        self.index = PeriodicIndex(a.positions, a.cell, self.bound)
        self.cache = {}

    def local(self, o, h):
        if o not in self.cache:
            ids, xyz = self.index.near(o)
            # Bound cached neighbourhood memory on large and nearly full cells.
            if len(self.cache) >= 128:
                self.cache.pop(next(iter(self.cache)))
            self.cache[o] = (ids, xyz)
        ids, xyz = self.cache[o]
        bonded = self.near[o]["Al"] | self.near[o]["Si"]
        metal = np.isin(ids, list(bonded)) & (np.sum(xyz**2, axis=1) < 2.36**2)
        hydrogen = (ids == h) & (np.sum(xyz**2, axis=1) < 1.24**2)
        return ids, xyz, open_direction(xyz, metal, hydrogen)

    def attempt(self, rng, limit=1, radius=5.0):
        a, rules = self.a, self.rules
        # Bound both the intact molecule and the final fragment around the
        # product Al. The pairwise sphere test also excludes TMA/DMA clashes.
        extent = max(
            np.linalg.norm(x - self.dma[0], axis=1).max() for x in (self.tma, self.dma)
        )
        gap = float(max(2 * radius, 2 * extent + 2 * max(RADII.values()) * rules.scale))
        centres, products = [], []
        ids = list(self.oh)
        rng.shuffle(ids)
        result = {
            "events": [],
            "sites_before": len(ids),
            "blocked": 0,
            "spacing_deferred": 0,
            "min_spacing_A": gap,
            "ch4": 0,
            "tma_trials": 0,
            "tma_blocked": 0,
            "dma_trials": 0,
            "dma_blocked": 0,
            "sites_checked": 0,
            "search_radius_A": self.bound,
        }
        for o in ids:
            h = self.oh[o]
            result["sites_checked"] += 1
            if centres and not separated(
                a.positions[o], centres, a.cell, a.pbc, gap - BOND
            ):
                result["spacing_deferred"] += 1
                continue
            neighbours, xyz, direction = self.local(o, h)
            numbers = a.numbers[neighbours]
            # TMA sees the donor H. DMA sees the same neighbours after H loss.
            tlim = limits(self.tnums, numbers, rules.scale)
            rest = xyz[neighbours != h]
            dlim = limits(self.dnums, numbers[neighbours != h], rules.scale)
            any_contact = deferred = False
            for frame in frames(direction, rng, rules.trials):
                result["tma_trials"] += 1
                pose = self.tma @ frame.T
                if not clear(pose, xyz, tlim):
                    continue
                any_contact = True
                trial = self.dma @ frame.T
                result["dma_trials"] += 1
                if not clear(trial, rest, dlim):
                    continue
                centre = a.positions[o] + trial[0]
                if centres and not separated(centre, centres, a.cell, a.pbc, gap):
                    deferred = True
                    continue
                break
            else:
                if deferred:
                    result["spacing_deferred"] += 1
                    continue
                result["dma_blocked" if any_contact else "tma_blocked"] += 1
                result["blocked"] += 1
                continue
            centres.append(centre)
            products.append(a.positions[o] + trial)
            result["ch4"] += 1
            result["events"].append(
                {
                    "path": "single",
                    "sites": [o],
                    "H": h,
                    "ch4": 1,
                    "axis": frame[:, 2].tolist(),
                    "rotation": frame.tolist(),
                    "TMA_xyz_A": (pose + a.positions[o]).tolist(),
                    "neighbour_images": len(xyz),
                }
            )
            if len(centres) >= limit:
                break
        if not products:
            return a, result
        return assemble(a, result["events"], products, self.dnums), result
