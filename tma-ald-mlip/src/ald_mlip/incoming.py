"""Random OH selection with a local, direction-independent TMA and DMA steric test."""

from functools import lru_cache

import numpy as np
from ase import Atoms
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

    def attempt(self, rng):
        a, rules = self.a, self.rules
        ids = list(self.oh)
        rng.shuffle(ids)
        result = {
            "events": [],
            "sites_before": len(ids),
            "blocked": 0,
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
            neighbours, xyz, direction = self.local(o, h)
            numbers = a.numbers[neighbours]
            # TMA sees the donor H. DMA sees the same neighbours after H loss.
            tlim = limits(self.tnums, numbers, rules.scale)
            rest = xyz[neighbours != h]
            dlim = limits(self.dnums, numbers[neighbours != h], rules.scale)
            any_contact = False
            for frame in frames(direction, rng, rules.trials):
                result["tma_trials"] += 1
                pose = self.tma @ frame.T
                if not clear(pose, xyz, tlim):
                    continue
                any_contact = True
                trial = self.dma @ frame.T
                result["dma_trials"] += 1
                if clear(trial, rest, dlim):
                    break
            else:
                result["dma_blocked" if any_contact else "tma_blocked"] += 1
                result["blocked"] += 1
                continue
            b = a.copy()
            del b[h]
            b.extend(Atoms(numbers=self.dnums, positions=a.positions[o] + trial))
            balanced(a, b, "TMA", 1, 1)
            result["ch4"] = 1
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
            return b, result
        return a, result
