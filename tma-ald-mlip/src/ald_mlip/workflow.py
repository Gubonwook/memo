"""Ordered reference -> adsorption pose -> relaxed product -> energy cycle."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.io import read, write
from ase.optimize import BFGS

from .calculators import make_calculator
from .structures import (
    MATERIALS, assemble_adsorption, assemble_exchange_product,
    assert_balanced_reaction, build_methane, build_surface, build_tma,
    formula_counts,
)


def write_xyz(path: Path, atoms: Atoms) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, atoms, format="extxyz")


def load_xyz(path: Path) -> Atoms:
    return read(path, format="extxyz")


def generate_inputs(dest: Path, *, repeat: int = 2) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    manifest = {"surface_model": "one dissociated H2O on cleaved crystalline alpha surface",
                "status": "unrelaxed initial guesses; NOT validated DFT structures",
                "repeat_xy": [repeat, repeat], "materials": {}}
    for material in MATERIALS:
        base, hydroxylated = build_surface(material, repeat=repeat)
        folder = dest / material
        write_xyz(folder / "pristine_slab_initial.xyz", base)
        write_xyz(folder / "surface_oh_initial.xyz", hydroxylated)
        # Preview geometries only. Actual calculation poses must be remade in
        # `assemble` from the independently relaxed reference structures.
        tma = build_tma()
        ch4 = build_methane()
        adduct = assemble_adsorption(hydroxylated, tma)
        product = assemble_exchange_product(hydroxylated, tma)
        assert_balanced_reaction(hydroxylated, tma, product, ch4)
        write_xyz(folder / "tma_adduct_PREVIEW_unrelaxed.xyz", adduct)
        write_xyz(folder / "mma_product_PREVIEW_unrelaxed.xyz", product)
        manifest["materials"][material] = {
            "pristine_atoms": len(base), "hydroxylated_atoms": len(hydroxylated),
            "oh_o_index": hydroxylated.info["oh_o_index"],
            "oh_h_index": hydroxylated.info["oh_h_index"],
            "oh_anchor_index": hydroxylated.info["oh_anchor_index"],
            "partner_o_index": hydroxylated.info["partner_o_index"],
            "partner_h_index": hydroxylated.info["partner_h_index"],
            "surface_formula": hydroxylated.get_chemical_formula(),
        }
    write_xyz(dest / "gas" / "tma_initial.xyz", build_tma())
    write_xyz(dest / "gas" / "ch4_initial.xyz", build_methane())
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def _relax_one(input_path: Path, output_path: Path, *, backend: str, model: str | None,
               device: str, fmax: float, steps: int) -> dict:
    atoms = load_xyz(input_path)
    # Fresh instance avoids cross-system cached results/state from MLIP calculators.
    atoms.calc = make_calculator(backend, device=device, model=model)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    dyn = BFGS(atoms, logfile=str(output_path.with_suffix(".log")),
               trajectory=str(output_path.with_suffix(".traj")), maxstep=0.12)
    converged = bool(dyn.run(fmax=fmax, steps=steps))
    energy = float(atoms.get_potential_energy())
    forces = atoms.get_forces()  # Constraints zero-out fixed-atom forces.
    actual_fmax = float(np.linalg.norm(forces, axis=1).max())
    atoms.info["status"] = "RELAXED" if converged else "NOT_CONVERGED"
    write_xyz(output_path, atoms)
    return {"file": str(output_path), "energy_ev": energy,
            "converged": converged, "fmax_ev_per_ang": actual_fmax,
            "n_steps": dyn.get_number_of_steps(), "n_atoms": len(atoms),
            "formula": atoms.get_chemical_formula(), "pbc": atoms.pbc.tolist()}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def relax_references(inputs: Path, work: Path, *, backend: str, model: str | None,
                     device: str, fmax: float, steps: int) -> dict:
    if (work / "calculator.json").exists():
        raise FileExistsError("Existing work/calculator.json; use a NEW --work for each run/model")
    if backend == "lj-test":
        print("WARNING: lj-test energies have NO CHEMICAL MEANING. Smoke-test only.")
    identity = {"backend": backend, "model": model or "default", "device": device,
                "fmax": fmax, "max_steps": steps,
                "warning": "screening energies only; no transition state or DFT validation"}
    results = {"calculator": identity, "gas": {}, "materials": {}}
    try:
        for species in ("tma", "ch4"):
            results["gas"][species] = _relax_one(
                inputs / "gas" / f"{species}_initial.xyz",
                work / "gas" / f"{species}_relaxed.xyz", backend=backend,
                model=model, device=device, fmax=fmax, steps=steps)
        for material in MATERIALS:
            results["materials"][material] = {"surface": _relax_one(
                inputs / material / "surface_oh_initial.xyz",
                work / material / "surface_oh_relaxed.xyz", backend=backend,
                model=model, device=device, fmax=fmax, steps=steps)}
    finally:
        _write_json(work / "references.json", results)
        _write_json(work / "calculator.json", identity)
    return results


def assemble_complexes(work: Path) -> dict:
    refs = _read_json(work / "references.json")
    if not all(r["converged"] for r in refs["gas"].values()):
        raise ValueError("Relax gas references first (all must converge)")
    tma = load_xyz(work / "gas" / "tma_relaxed.xyz")
    methane = load_xyz(work / "gas" / "ch4_relaxed.xyz")
    result = {}
    for material in MATERIALS:
        if not refs["materials"][material]["surface"]["converged"]:
            raise ValueError(f"{material} surface did not converge; inspect first")
        surface = load_xyz(work / material / "surface_oh_relaxed.xyz")
        adduct = assemble_adsorption(surface, tma)
        product = assemble_exchange_product(surface, tma)
        assert_balanced_reaction(surface, tma, product, methane)
        write_xyz(work / material / "tma_adduct_initial.xyz", adduct)
        write_xyz(work / material / "mma_product_initial.xyz", product)
        result[material] = {"reactants": dict(formula_counts(surface) + formula_counts(tma)),
                            "products": dict(formula_counts(product) + formula_counts(methane)),
                            "adduct_n_atoms": len(adduct), "product_n_atoms": len(product)}
    _write_json(work / "assembly.json", result)
    return result


def relax_complexes(work: Path, *, device: str, fmax: float, steps: int) -> dict:
    if not (work / "assembly.json").exists():
        raise FileNotFoundError("Run assemble after relaxing references")
    identity = _read_json(work / "calculator.json")
    result = {}
    try:
        for material in MATERIALS:
            result[material] = {}
            for stem in ("tma_adduct", "mma_product"):
                result[material][stem] = _relax_one(
                    work / material / f"{stem}_initial.xyz",
                    work / material / f"{stem}_relaxed.xyz",
                    backend=identity["backend"],
                    model=None if identity["model"] == "default" else identity["model"],
                    device=device, fmax=fmax, steps=steps)
    finally:
        _write_json(work / "complexes.json", result)
    return result


def analyze(work: Path) -> dict:
    refs = _read_json(work / "references.json")
    complexes = _read_json(work / "complexes.json")
    if refs["calculator"]["backend"] == "lj-test":
        raise ValueError("lj-test is a non-physical smoke test: refusing energy report")
    for name, state in refs["gas"].items():
        if not state["converged"]:
            raise ValueError(f"Gas {name} relaxation not converged")
    e_tma = refs["gas"]["tma"]["energy_ev"]
    e_ch4 = refs["gas"]["ch4"]["energy_ev"]
    out = {"model": refs["calculator"], "units": "eV", "surfaces": {}}
    for material in MATERIALS:
        s = refs["materials"][material]["surface"]
        a = complexes[material]["tma_adduct"]
        p = complexes[material]["mma_product"]
        if not all(x["converged"] for x in (s, a, p)):
            raise ValueError(f"{material}: surface/adduct/product optimization not converged")
        e_s, e_a, e_p = (x["energy_ev"] for x in (s, a, p))
        e_ads = e_a - e_s - e_tma
        e_ligand_from_adduct = e_p + e_ch4 - e_a
        e_overall = e_p + e_ch4 - e_s - e_tma
        out["surfaces"][material] = {
            "adsorption_ev": e_ads,
            "ligand_exchange_from_adduct_ev": e_ligand_from_adduct,
            "overall_exchange_ev": e_overall,
            "energy_cycle_residual_ev": e_ads + e_ligand_from_adduct - e_overall,
        }
    _write_json(work / "reaction_energies.json", out)
    return out
