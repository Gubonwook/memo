"""Construct crystalline starter slabs, molecules, and balanced reaction structures.

The OH decoration is intentionally minimal and *not* a validated termination.
Use a DFT-validated/experimentally motivated surface for publishable energies.
"""

from __future__ import annotations

from collections import Counter
from math import cos, pi, sin, sqrt

import numpy as np
from ase import Atom, Atoms
from ase.build import molecule
from ase.constraints import FixAtoms
from ase.geometry import find_mic
from pymatgen.core import Lattice, Structure
from pymatgen.core.surface import SlabGenerator
from pymatgen.io.ase import AseAtomsAdaptor

MATERIALS = ("Al2O3", "SiO2")


def bulk_structure(material: str) -> Structure:
    """Published ambient-pressure *alpha* crystal prototypes, not ALD amorphous films."""
    if material == "Al2O3":
        # Corundum (R-3c, hexagonal setting), Newnham/de Haan coordinates.
        return Structure.from_spacegroup(
            167,
            Lattice.hexagonal(4.759, 12.991),
            ["Al", "O"],
            [[0, 0, 0.3522], [0.3060, 0, 0.25]],
        )
    if material == "SiO2":
        # Low quartz P3_121 (not P3_221); symmetry-consistent 3 Si + 6 O cell.
        return Structure.from_spacegroup(
            152,
            Lattice.hexagonal(4.9130, 5.4047),
            ["Si", "O"],
            [[0.5301, 0, 1 / 3], [0.4139, 0.1466, 0.1188]],
        )
    raise ValueError(f"Unknown material: {material}")


def _pick_surface_cation(slab: Atoms, material: str) -> int:
    """Pick an exposed undercoordinated Al/Si for attaching one terminal OH."""
    z = slab.positions[:, 2]
    zmax = float(z.max())
    cation = "Al" if material == "Al2O3" else "Si"
    cutoff = 2.25 if material == "Al2O3" else 1.90
    center = 0.5 * (slab.cell[0, :2] + slab.cell[1, :2])
    oxygen_indices = [i for i, atom in enumerate(slab) if atom.symbol == "O"]
    candidates = [i for i, atom in enumerate(slab)
                  if atom.symbol == cation and z[i] >= zmax - 1.5]
    if not candidates:
        raise ValueError(f"No exposed {cation} found on {material} surface")

    def rank(i: int) -> tuple[float, float, float]:
        n_oxygen = sum(slab.get_distance(i, j, mic=True) < cutoff for j in oxygen_indices)
        return (n_oxygen, -float(z[i]), float(np.linalg.norm(slab.positions[i, :2] - center)))

    return min(candidates, key=rank)


def build_surface(material: str, *, repeat: int = 2, slab_ang: float = 13.0,
                  vacuum_ang: float = 20.0, freeze_ang: float = 3.5) -> tuple[Atoms, Atoms]:
    """Return pristine slab and one dissociatively adsorbed H2O (both unrelaxed)."""
    if repeat < 2:
        raise ValueError("repeat >= 2 required to limit lateral TMA periodic-image overlap")
    generator = SlabGenerator(
        bulk_structure(material), (0, 0, 1), min_slab_size=slab_ang,
        min_vacuum_size=vacuum_ang, center_slab=True,
    )
    slabs = generator.get_slabs()
    if not slabs:
        raise ValueError(f"Pymatgen could not make a {material} slab")
    # Select smallest (dipole, size) among terminations. Does not guarantee physical OH coverage.
    slab_pm = min(slabs, key=lambda s: (abs(float(s.dipole[2])), len(s)))
    base = AseAtomsAdaptor.get_atoms(slab_pm).repeat((repeat, repeat, 1))
    # Pymatgen attaches symmetry site labels to the bare slab; these arrays do
    # not have values for newly appended O/H and break ASE extxyz round-trips.
    for name in ("bulk_equivalent", "bulk_wyckoff"):
        base.arrays.pop(name, None)
    base.pbc = [True, True, False]
    base.info = {"material": material, "surface": "alpha crystal (001), idealized",
                 "status": "UNRELAXED", "warning": "not a validated hydroxylation"}
    zmin = float(base.positions[:, 2].min())
    frozen = [i for i, pos in enumerate(base.positions) if pos[2] < zmin + freeze_ang]
    base.set_constraint(FixAtoms(indices=frozen))

    hydrated = base.copy()
    cation_idx = _pick_surface_cation(hydrated, material)
    metal_xyz = hydrated.positions[cation_idx].copy()
    # Protonate a nearby lattice O before appending the designated terminal
    # OH. Removing its H in assemble_exchange_product keeps these IDs valid.
    offsets, distances = find_mic(base.positions - metal_xyz, base.cell, base.pbc)
    candidates = []
    for i in np.argsort(distances):
        if base[i].symbol != "O" or distances[i] > 3.6 or offsets[i, 2] < -1.6:
            continue
        for tilt in (0.0, 0.4, 0.8):
            direction = np.array([0., 0., 1.]) + tilt * offsets[i] / distances[i]
            pos = base.positions[i] + 0.98 * direction / np.linalg.norm(direction)
            _, d = find_mic(base.positions - pos, base.cell, base.pbc)
            gap = np.delete(d, i).min()
            if gap > 1.3 and np.linalg.norm(pos - metal_xyz - [0, 0, 1.7]) > 1.4:
                candidates.append((gap - 0.25 * distances[i], int(i), pos))
    if not candidates:
        raise ValueError("No accessible lattice oxygen for water dissociation")
    _, partner, h_pos = max(candidates, key=lambda item: item[0])
    partner_h = len(hydrated)
    hydrated.append(Atom("H", h_pos))
    new_oxygen_xyz = metal_xyz + np.array([0, 0, 1.82 if material == "Al2O3" else 1.63])
    hydrated.append(Atom("O", new_oxygen_xyz))
    site = len(hydrated) - 1
    # Try slightly tilted OH vectors; select one maximizing clearance from *other* atoms.
    directions = np.array([[0.35, 0.18, 0.92], [-0.5, 0.2, 0.84],
                           [0, -0.5, 0.86], [0, 0, 1.0]], dtype=float)
    best_h = None
    best_clearance = -1.0
    for direction in directions:
        pos = new_oxygen_xyz + 0.98 * direction / np.linalg.norm(direction)
        # Use min-image in xy when checking nearest neighboring atoms.
        probe = hydrated.copy()
        probe.append(Atom("H", pos))
        clearance = min(probe.get_distance(len(probe) - 1, j, mic=True)
                        for j in range(len(probe) - 1) if j != site)
        if clearance > best_clearance:
            best_clearance, best_h = clearance, pos
    if best_clearance < 0.85:
        raise ValueError(f"Unsafe OH placement: nearest non-bonded atom {best_clearance:.2f} Å")
    hydrated.append(Atom("H", best_h))
    hydrated.info = dict(base.info)
    hydrated.info.update({"oh_o_index": int(site), "oh_h_index": int(len(hydrated) - 1),
                          "oh_anchor_index": int(cation_idx),
                          "partner_o_index": partner, "partner_h_index": partner_h,
                          "termination": "dissociated H2O on a surface cation and lattice O",
                          "warning": "unrelaxed water pair; other dangling bonds may remain"})
    return base, hydrated


def _methyl_group(al: np.ndarray, theta: float, rise: float = 0.0) -> list[Atom]:
    radial = np.array([cos(theta), sin(theta), 0.0])
    tangent = np.array([-sin(theta), cos(theta), 0.0])
    vertical = np.array([0.0, 0.0, 1.0])
    carbon = al + 1.96 * radial + rise * vertical
    out = [Atom("C", carbon)]
    for angle in (0.0, 2 * pi / 3, 4 * pi / 3):
        hvec = (radial / 3 + sqrt(8 / 9) *
                (cos(angle) * tangent + sin(angle) * vertical))
        out.append(Atom("H", carbon + 1.09 * hvec))
    return out


def build_tma() -> Atoms:
    """Idealized Al(CH3)3 monomer, 1 Al + 3 C + 9 H."""
    al = np.zeros(3)
    atoms = Atoms([Atom("Al", al)])
    for angle in (0.0, 2 * pi / 3, 4 * pi / 3):
        atoms.extend(Atoms(_methyl_group(al, angle)))
    atoms.center(vacuum=9.0)
    atoms.pbc = False
    atoms.info = {"species": "TMA monomer", "status": "UNRELAXED"}
    return atoms


def build_methane() -> Atoms:
    mol = molecule("CH4")
    mol.center(vacuum=9.0)
    mol.pbc = False
    mol.info = {"species": "CH4", "status": "UNRELAXED"}
    return mol


def _site(surface: Atoms) -> tuple[int, int]:
    if "oh_o_index" not in surface.info or "oh_h_index" not in surface.info:
        raise ValueError("Input surface needs oh_o_index and oh_h_index metadata")
    o, h = int(surface.info["oh_o_index"]), int(surface.info["oh_h_index"])
    if surface[o].symbol != "O" or surface[h].symbol != "H":
        raise ValueError("OH site metadata does not match atom species")
    if abs(surface.get_distance(o, h, mic=True) - 0.98) > 0.55:
        raise ValueError("OH site stretched/broken; inspect the relaxed surface")
    return o, h


def assemble_adsorption(surface: Atoms, tma: Atoms) -> Atoms:
    """Lewis acid-base precursor; a starting pose, not an adsorption minimum."""
    o, _ = _site(surface)
    frag = tma.copy()
    frag.positions -= frag.positions[0].copy()
    frag.positions += surface.positions[o] + np.array([0, 0, 2.65])
    combined = surface.copy() + frag
    combined.info = dict(surface.info)
    combined.info.update({"state": "TMA_adduct", "status": "UNRELAXED"})
    return combined


def assemble_exchange_product(surface: Atoms, tma: Atoms) -> Atoms:
    """Surface-O-Al(CH3)2; one methyl + surface proton released as gas CH4.

    The gas-phase CH4 is in a *separate* file for the reaction-energy cycle.
    """
    o, h = _site(surface)
    product = surface.copy()
    del product[h]
    product.info = dict(surface.info)
    product.info.pop("oh_h_index", None)
    product.info.update({"state": "surface_O_AlCH3_2", "status": "UNRELAXED"})
    al_pos = surface.positions[o] + np.array([0.0, 0.0, 1.85])
    frag = Atoms([Atom("Al", al_pos)])
    # Two remaining methyl groups; the third has been released as CH4.
    for angle in (2 * pi / 3, 4 * pi / 3):
        frag.extend(Atoms(_methyl_group(al_pos, angle, rise=0.35)))
    product += frag
    return product


def formula_counts(atoms: Atoms) -> Counter[str]:
    return Counter(atoms.get_chemical_symbols())


def assert_balanced_reaction(surface: Atoms, tma: Atoms, product: Atoms,
                             methane: Atoms) -> None:
    left = formula_counts(surface) + formula_counts(tma)
    right = formula_counts(product) + formula_counts(methane)
    if left != right:
        raise ValueError(f"Unbalanced exchange reaction: reactants={left}, products={right}")
