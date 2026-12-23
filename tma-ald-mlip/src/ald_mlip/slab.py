"""Common +z slab and constraint checks (distances in Å)."""

import numpy as np
from ase.constraints import FixAtoms
from ase.neighborlist import neighbor_list


def fixed(a):
    if any(not isinstance(c, FixAtoms) for c in a.constraints):
        raise ValueError("Only ASE FixAtoms constraints are supported")
    return {int(i) for c in a.constraints for i in c.get_indices()}


def validate_slab(a):
    if not np.isfinite(a.positions).all() or not np.isfinite(a.cell.array).all():
        raise ValueError("Non-finite geometry")
    if not np.array_equal(a.pbc, [True, True, False]) or not np.allclose(
        a.cell[:2, 2], 0
    ):
        raise ValueError("Use a +z slab, xy periodic only, a and b in xy")
    area = np.linalg.norm(np.cross(*a.cell[:2]))
    if area < 7 * max(a.cell.lengths()[:2]) or a.cell[2, 2] <= 0:
        raise ValueError(
            "Use a wider cell (both lateral heights >= 7 Å) and positive c_z"
        )
    if len(fixed(a)) == len(a):
        raise ValueError("All atoms are fixed")
    if np.min(a.positions[:, 2]) < 0 or np.max(a.positions[:, 2]) > a.cell[2, 2] - 2:
        raise ValueError("Center slab and increase vacuum above the growth front")
    if len(neighbor_list("i", a, 0.57)):
        raise ValueError("Overlapping atoms (<0.57 Å)")
