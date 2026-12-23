"""Optional M-O-M cleavage trial for a dry bridge. No calibrated rate."""

import numpy as np
from ase import Atoms
from ase.geometry import find_mic


def candidates(a, inv, probe, visible):
    """Only two-coordinate, unprotonated, homometallic bridges."""
    for o, n in sorted(inv.near.items()):
        if a.symbols[o] != "O" or n["H"] or o in inv.locked:
            continue
        anchors = n["Al"] | n["Si"]
        if len(anchors) != 2 or (n["Al"] and n["Si"]):
            continue
        if anchors & inv.locked or any(inv.near[m]["C"] for m in anchors):
            continue
        if visible(a, o, [], probe):
            yield (o, *sorted(anchors))


def open_bridge(a, ids, phi):
    """X-O-Y + TMA -> X-O-AlMe2 + Y-Me, with Y-O contact broken."""
    from .pulses import UP, methyl, unit

    _o, x, y = ids
    delta = a.get_distance(x, y, vector=True, mic=True)
    horizontal = delta - delta[2] * UP
    if np.linalg.norm(horizontal) < 2.25 or abs(delta[2]) > 1.5:
        return None
    right = unit(horizontal)
    side = np.cross(UP, right)
    length = 1.63 if a.symbols[x] == "Si" else 1.82
    # Keep X-O near its nominal length, turn the oxygen toward free space.
    oxygen = a.positions[x] + length * unit(UP + 0.18 * right)
    if find_mic(oxygen - a.positions[y], a.cell, a.pbc)[1] < 2.55:
        return None
    axis = unit(UP - 0.25 * right)
    al = oxygen + 1.82 * axis
    transverse = side * np.cos(phi) + np.cross(axis, side) * np.sin(phi)
    coords = [al]
    for sign in (-1, 1):
        coords.extend(methyl(al, 0.5 * axis + sign * np.sqrt(0.75) * transverse, phi))
    direction = unit(UP + 0.25 * right)
    length = 1.87 if a.symbols[y] == "Si" else 1.96
    coords.extend(methyl(a.positions[y], direction, phi, length))
    return oxygen, Atoms("AlCH3CH3CH3", coords)


def try_open(a, ids, phi, scale, probe):
    from .pulses import fits

    o, x, y = ids
    candidate = open_bridge(a, ids, phi)
    if candidate is None:
        return None
    pos, frag = candidate
    # The two intended contacts are handled separately from collision tests.
    mask = np.ones(len(a), bool)
    mask[[x, o]] = False
    if not fits(a[mask], Atoms("O", [pos]), 0, scale):
        return None
    surface = a.copy()
    surface.positions[o] = pos
    if not fits(surface, frag[:9], probe, scale):
        return None
    mask[:] = True
    mask[y] = False
    rest = surface[mask] + frag[:9]
    if not fits(rest, frag[9:], 0, scale):
        return None
    if (
        np.min(find_mic(frag.positions[10:] - surface.positions[y], a.cell, a.pbc)[1])
        < 1.65
    ):
        return None
    return pos, frag


def verify_openings(a, events):
    for e in events:
        if e.get("path") != "opening":
            continue
        o, x, y, al, c = e["product_indices"]
        metal = a.symbols[y]
        cutoff = 2.05 if metal == "Si" else 2.35
        if (
            a.get_distance(y, o, mic=True) <= cutoff
            or a.get_distance(x, o, mic=True) > cutoff
            or a.get_distance(al, o, mic=True) > 2.35
            or a.get_distance(y, c, mic=True) > (2.10 if metal == "Si" else 2.36)
        ):
            raise RuntimeError(
                "Dry bridge opening did not retain intended connectivity"
            )
