"""One intact TMA starting pose and its local relaxation diagnostics."""

from __future__ import annotations

import numpy as np

from .dynamics import relax
from .engine import dump, snapshot
from .pulses import UP, Rules, balanced, fits, inventory, unit, validate
from .structures import build_tma


def relax_stage(atoms, folder, calc, cfg, gas=False):
    folder.mkdir()
    atoms.info["status"] = "UNRELAXED"
    snapshot(folder / "initial.xyz", atoms)
    if not gas:
        validate(atoms)
    try:
        result = relax(
            atoms, calc, folder, cfg.fmax, cfg.steps, validate=None if gas else validate
        )
    except (RuntimeError, ValueError, FloatingPointError) as exc:
        atoms.info["status"] = "FAILED"
        snapshot(folder / "failed.xyz", atoms)
        dump(folder / "failure.json", {"error": str(exc)})
        raise
    atoms.info["status"] = "GEOMETRY_ONLY" if calc is None else "RELAXED"
    snapshot(folder / "final.xyz", atoms)
    dump(folder / "relax.json", result)
    return result.get("energy_eV")


def _pose(slab, gas, o, h, phi, tilt, distance):
    oh = slab.get_distance(o, h, vector=True, mic=True)
    side = oh - oh[2] * UP
    # Approach the lone-pair side rather than the O-H vector.
    away = (
        -unit(side)
        if np.linalg.norm(side) > 0.05
        else np.array([np.cos(phi), np.sin(phi), 0.0])
    )
    axis = np.cos(tilt) * UP + np.sin(tilt) * away
    mol = gas.copy()
    mol.positions -= gas.positions[0]
    mol.rotate(np.degrees(phi), "z", center=(0, 0, 0))
    mol.rotate(UP.copy(), axis.copy(), center=(0, 0, 0))
    mol.positions += slab.positions[o] + distance * axis
    return mol


def _diagnose(a, al, o, h):
    inv = inventory(a)
    carbon = [i for i in range(al + 1, len(a)) if a.symbols[i] == "C"]
    return {
        "O": o,
        "H": h,
        "Al": al,
        "C": carbon,
        "O_H_A": float(a.get_distance(o, h, mic=True)),
        "O_Al_A": float(a.get_distance(o, al, mic=True)),
        "Al_C_A": a.get_distances(al, carbon, mic=True).tolist(),
        "H_C_A": a.get_distances(h, carbon, mic=True).tolist(),
        "OH_retained": inv.oh.get(o) == h,
        "CH3_on_TMA": sum(owner == al for owner, _ in inv.methyl.values()),
        "original_CH3_retained": all(
            c in inv.methyl
            and inv.methyl[c][0] == al
            and inv.methyl[c][1] == list(range(c + 1, c + 4))
            for c in carbon
        ),
        "bridging_CH3": sorted(inv.bridges),
    }


def classify(d):
    if not d["OH_retained"]:
        return "proton_moved"
    if d["CH3_on_TMA"] != 3 or not d["original_CH3_retained"]:
        return "ligand_changed"
    if not 1.6 <= d["O_Al_A"] <= 2.85:
        return "outside_target_contact"
    return "intact_contact"


def first_contact(slab, calc, cfg, folder, terminal, e_surface):
    """Prepare one pose. Do not replace it after an unexpected relaxation."""
    if not terminal:
        raise RuntimeError("No exposed terminal OH. Inspect 01_surface/sites.json.")
    if cfg.oxygen is not None and cfg.oxygen not in terminal:
        raise ValueError(
            "Requested O is not an exposed terminal OH. See 01_surface/sites.json."
        )
    # A central site is easy to inspect in a single displayed periodic cell.
    centre = 0.5 * (slab.cell[0, :2] + slab.cell[1, :2])
    o = (
        cfg.oxygen
        if cfg.oxygen is not None
        else min(terminal, key=lambda i: np.linalg.norm(slab.positions[i, :2] - centre))
    )
    h = inventory(slab).oh[o]
    tma = build_tma()
    e_tma = relax_stage(tma, folder / "02_gas_TMA", calc, cfg, gas=True)
    gas = inventory(tma)
    if len(gas.methyl) != 3 or any(x[0] != 0 for x in gas.methyl.values()):
        raise RuntimeError("TMA reference changed. Inspect 02_gas_TMA/final.xyz.")
    rules = Rules()
    offset = float(np.random.default_rng(cfg.seed).uniform(0, 2 * np.pi))
    log = {
        "O": o,
        "H": h,
        "Al": len(slab),
        "surface_eV": e_surface,
        "TMA_eV": e_tma,
        "attempts": [],
    }
    path = folder / "contact.json"
    for attempt in range(3 * rules.trials):
        phi = offset + attempt * 2.39996323
        tilt = (30, 15, 45)[attempt % 3]
        mol = _pose(slab, tma, o, h, phi, np.radians(tilt), cfg.distance)
        ok = fits(slab, mol, rules.tma_probe, rules.scale)
        log["attempts"].append({"phi_rad": phi, "tilt_deg": tilt, "fits": ok})
        if ok:
            break
    else:
        dump(path, log)
        raise RuntimeError(
            "No sterically allowed pose at requested site. See contact.json."
        )
    trial = slab + mol
    balanced(slab, trial, "TMA", 1, 0)
    log["before"] = _diagnose(trial, len(slab), o, h)
    dump(path, log)
    if classify(log["before"]) != "intact_contact":
        snapshot(folder / "invalid_pose.xyz", trial)
        raise RuntimeError("Starting pose changed connectivity. See contact.json.")
    e = relax_stage(trial, folder / "03_TMA", calc, cfg)
    balanced(slab, trial, "TMA", 1, 0)
    d = _diagnose(trial, len(slab), o, h)
    status = "placed_only" if calc is None else classify(d)
    energy = e - e_surface - e_tma if status == "intact_contact" else None
    log.update(after=d, status=status, combined_eV=e, adsorption_eV=energy)
    dump(path, log)
    return {
        "O": o,
        "H": h,
        "Al": len(slab),
        "status": status,
        "O_Al_A": d["O_Al_A"],
        "O_H_A": d["O_H_A"],
        "CH3_on_TMA": d["CH3_on_TMA"],
        "adsorption_eV": energy,
    }
