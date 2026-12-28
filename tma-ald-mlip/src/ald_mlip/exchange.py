"""Local protonolysis of an already adsorbed dimethylaluminum fragment."""

from collections import defaultdict

import numpy as np
from ase.geometry import find_mic
from scipy.spatial.transform import Rotation

from .pulses import balanced, fits, inventory, mobile, unit
from .spatial import PeriodicIndex


def _shift(a, al, anchor, donor):
    # Nearest point on the intersection of the two O-centered spheres.
    v = a.get_distance(anchor, donor, vector=True, mic=True)
    d = np.linalg.norm(v)
    if not 2.3 <= d <= 3.45:
        return None
    old = a.get_distance(anchor, al, vector=True, mic=True)
    axis = v / d
    radial = old - axis * (old @ axis)
    if np.linalg.norm(radial) < 0.1:
        return None
    displacement = v / 2 + unit(radial) * np.sqrt(1.82**2 - d**2 / 4) - old
    return displacement if np.linalg.norm(displacement) <= 1.85 else None


def _options(a, inv, rules):
    # Gas accessibility of an OH is irrelevant to local H transfer.
    oh, me = mobile(a, inv, np.inf)
    groups = defaultdict(list)
    for c, (al, _) in inv.methyl.items():
        groups[al].append(c)
    if not groups or not oh:
        return
    indexed = (
        len(groups) * len(oh) > 32
        and rules.exchange_reach > 0
        and np.array_equal(a.pbc, [True, True, False])
    )
    tree = (
        PeriodicIndex(a.positions, a.cell, rules.exchange_reach, list(oh))
        if indexed
        else None
    )
    for al, cs in groups.items():
        if len(cs) != 2 or al in inv.locked or any(c not in me for c in cs):
            continue
        oxygens = inv.near[al]["O"]
        donors = sorted(set(tree.near(al)[0].tolist())) if tree is not None else oh
        for donor in donors:
            h = oh[donor]
            if (
                tree is None
                and a.get_distance(al, donor, mic=True) > rules.exchange_reach
            ):
                continue
            # Require a proton donor attached to another surface cation.
            if not (inv.near[donor]["Si"] | (inv.near[donor]["Al"] - {al})):
                continue
            for anchor in sorted(oxygens - {donor}):
                if anchor in inv.oh:
                    continue
                shift = _shift(a, al, anchor, donor)
                if shift is None:
                    continue
                for c, other in (cs, cs[::-1]):
                    dist = a.get_distance(c, h, mic=True)
                    if dist <= 3.5 and other not in inv.bridges:
                        yield dist, al, c, other, anchor, donor, h, shift


def exchange(a, rules, rng, allow=None, *, limit=None, inv=None):
    """DMA + M-OH -> M-O-Al(CH3)-O* + CH4. No precursor consumed."""
    if inv is None:
        inv = inventory(a)
    options = list(_options(a, inv, rules))
    rng.shuffle(options)
    options.sort(key=lambda t: t[0])
    b = a.copy()
    removed, used, events = set(), set(), []
    drawn = {}
    for dist, al, c, other, anchor, donor, h, shift in options:
        if limit is not None and len(events) >= limit:
            break
        if used.intersection((al, donor, anchor)):
            continue
        if allow is not None and not allow(a, (donor,)):
            continue
        # Sample once per pair, not separately for both methyl orientations.
        key = (al, donor)
        if key not in drawn:
            drawn[key] = rng.random() < rules.exchange_weight
        if not drawn[key]:
            continue
        drop = {c, h, *inv.methyl[c][1]}
        moving = [al, other, *inv.methyl[other][1]]
        frag = b[moving]
        # Rigidly rotate the retained methyl towards the external bisector.
        # Reconstruct it in the same image as Al before applying the rotation.
        center = b.positions[al] + shift
        coords = find_mic(b.positions[moving] - b.positions[al], b.cell, b.pbc)[0]
        bonds = find_mic(b.positions[[anchor, donor]] - center, b.cell, b.pbc)[0]
        desired = unit(-bonds.sum(axis=0))
        rotation, _ = Rotation.align_vectors(desired[None, :], unit(coords[1])[None, :])
        frag.positions = center + rotation.apply(coords)
        keep = np.ones(len(b), bool)
        keep[list(removed | drop | set(moving))] = False
        if not fits(b[keep], frag, 0, rules.scale):
            continue
        # Do not break additional pre-existing Al-O contacts.
        old_o = sorted(inv.near[al]["O"])
        if (
            np.max(find_mic(b.positions[old_o] - frag.positions[0], b.cell, b.pbc)[1])
            > 2.35
        ):
            continue
        b.positions[moving] = frag.positions
        removed.update(drop)
        used.update((al, anchor, donor))
        events.append(
            {
                "internal": True,
                "path": "DMA_to_MMA",
                "Al": al,
                "sites": [anchor, donor],
                "C": c,
                "H": h,
                "CH_distance_A": float(dist),
                "ch4": 1,
            }
        )
    if removed:
        del b[sorted(removed)]
        for event in events:
            ids = [event["Al"], *event["sites"]]
            event["product_indices"] = [i - sum(j < i for j in removed) for i in ids]
    balanced(a, b, "TMA", 0, len(events))
    return b, {"events": events, "sites_before": len(drawn), "ch4": len(events)}


def check_exchange(a, events):
    for event in events:
        al, *oxygens = event["product_indices"]
        if any(a.get_distance(al, o, mic=True) > 2.35 for o in oxygens):
            raise RuntimeError("DMA exchange lost an Al-O anchor after relaxation")
