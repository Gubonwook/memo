"""Build a periodic, idealized oxide slab for first-TMA tests."""

from __future__ import annotations

import numpy as np
from ase import Atoms
from ase.build import make_supercell
from ase.constraints import FixAtoms
from ase.geometry import find_mic
from ase.neighborlist import neighbor_list
from pymatgen.core.surface import SlabGenerator
from pymatgen.io.ase import AseAtomsAdaptor

from .pulses import UP, unit
from .structures import bulk_structure
from .tma_water import audit

# 45 primitive basal cells. Equal sides, gamma ~ 87.796 degrees.
TRANSFORM = np.array([[7, 2, 0], [2, 7, 0], [0, 0, 1]])


def _hydrate(slab, metal, pairs, rng):
    """Add one terminal OH and one lattice proton per dissociated water."""
    z = slab.positions[:, 2]
    metals = np.flatnonzero(slab.numbers == (13 if metal == "Al" else 14))
    top = metals[z[metals] > z[metals].max() - 0.15]
    if not 1 <= pairs <= len(top):
        raise ValueError(f"Choose between 1 and {len(top)} dissociated waters.")
    i, j = neighbor_list("ij", slab, {(metal, "O"): 2.35 if metal == "Al" else 2.05})
    coordination = np.bincount(i, minlength=len(slab))
    used = set()
    mapping = []
    length = 1.82 if metal == "Al" else 1.63
    for m in rng.permutation(top):
        if len(mapping) == pairs:
            break
        m = int(m)
        x = slab.positions[m]
        # Prefer undercoordinated lattice oxygen close to the adsorption site.
        neighbors = [int(k) for k in j[i == m] if k not in used and z[k] > z[m] - 1.65]
        rng.shuffle(neighbors)
        neighbors.sort(key=lambda k: coordination[k])
        for o in neighbors:
            v = slab.get_distance(m, o, vector=True, mic=True)
            u = unit([v[0], v[1], 0])
            p = x + length * UP
            new = Atoms(
                "OHH",
                positions=[
                    p,
                    p + 0.98 * unit(UP - 0.45 * u),
                    slab.positions[o] + 0.98 * unit(UP + 0.50 * u),
                ],
            )
            vec = new.positions[:, None, :] - slab.positions
            distances = find_mic(vec.reshape(-1, 3), slab.cell, slab.pbc)[1].reshape(
                3, -1
            )
            distances[0, m] = distances[2, o] = np.inf
            if distances[0].min() < 1.55 or distances[1:].min() < 1.23:
                continue
            if new.get_distance(1, 2) < 1.35 or new.get_distance(0, 2) < 1.35:
                continue
            mapping.append([m, o, len(slab), len(slab) + 1, len(slab) + 2])
            used.add(o)
            slab.extend(new)
            break
    if len(mapping) != pairs:
        raise ValueError(
            f"Only {len(mapping)} water pairs could be placed. Reduce --waters."
        )
    return mapping


def build_cell(
    material="Al2O3",
    *,
    waters=23,
    seed=7,
    native=False,
    thickness=10.0,
    freeze=3.5,
    vacuum=40.0,
):
    if (
        not np.isfinite([thickness, freeze, vacuum]).all()
        or thickness <= 0
        or freeze < 0
        or vacuum < 8
    ):
        raise ValueError("Check thickness, freeze and top vacuum (>=8 Å).")
    gen = SlabGenerator(
        bulk_structure(material),
        (0, 0, 1),
        min_slab_size=thickness,
        min_vacuum_size=20,
        center_slab=True,
    )
    primitive = AseAtomsAdaptor.get_atoms(
        min(gen.get_slabs(), key=lambda s: (abs(s.dipole[2]), len(s)))
    )
    primitive = Atoms(
        numbers=primitive.numbers,
        positions=primitive.positions,
        cell=primitive.cell,
        pbc=[True, True, False],
    )
    slab = make_supercell(primitive, TRANSFORM)
    cell = slab.cell.array.copy()
    if not native:
        slab.set_cell(np.diag([30.0, 30.0, cell[2, 2]]), scale_atoms=True)
    strain = (
        np.linalg.svd(
            np.linalg.solve(cell[:2, :2], slab.cell.array[:2, :2]), compute_uv=False
        )
        - 1
    )
    slab.positions[:, 2] += 6.0 - slab.positions[:, 2].min()
    height = float(np.ptp(slab.positions[:, 2]))
    if freeze >= height:
        raise ValueError("Bottom constraint would freeze the entire substrate.")
    if freeze:
        slab.set_constraint(FixAtoms(mask=slab.positions[:, 2] <= 6 + freeze))
    bare = len(slab)
    mapping = _hydrate(
        slab, "Al" if material == "Al2O3" else "Si", waters, np.random.default_rng(seed)
    )
    slab.cell[2, 2] = slab.positions[:, 2].max() + vacuum
    slab.info = {"material": material, "status": "UNRELAXED", "waters": waters}
    audit(slab)
    return slab, {
        "bare_atoms": bare,
        "oxide_span_A": height,
        "native_xy_A": cell[:2, :2].tolist(),
        "principal_strain_percent": (100 * strain).tolist(),
        "top_vacuum_A": vacuum,
        "water_indices_metal_latticeO_newO_newH_latticeH": mapping,
    }
