"""Move only the reaction core. Keep original indices and slab constraints on writeback."""

from __future__ import annotations

import numpy as np
from ase.constraints import FixAtoms

from .dynamics import relax
from .engine import dump, snapshot
from .pulses import validate
from .slab import fixed


def masks(distances, locked, radius, buffer, crop):
    active = distances <= radius
    active[list(locked)] = False
    included = distances <= radius + buffer if crop else np.ones_like(active)
    return active, included


def force_error(reference, local):
    error = np.linalg.norm(local - reference, axis=1)
    if not np.isfinite(error).all():
        raise FloatingPointError("Non-finite reference or cropped forces")
    return {
        "max_delta_eV_A": float(error.max()),
        "rms_delta_eV_A": float(np.sqrt(np.mean(error**2))),
    }


def compare_at(a, calc, active, cropped, al, cfg):
    # Use exactly the same coordinates, masks and atom ordering in each evaluation.
    ref = a.copy()
    cut = a[np.flatnonzero(cropped)]
    ref.calc = cut.calc = calc
    full = ref.get_forces(apply_constraint=False)[active].copy()
    sub = cut.get_forces(apply_constraint=False)[active[cropped]]
    report = force_error(full, sub)
    report.update(
        crop_count=len(cut),
        active_ids=np.flatnonzero(active).tolist(),
        full_forces_eV_A=full.tolist(),
        crop_forces_eV_A=sub.tolist(),
        centre_delta_eV_A=float(
            np.linalg.norm(
                (full - sub)[np.isin(np.flatnonzero(active), al)], axis=1
            ).max()
        ),
        exceeds_fmax=report["max_delta_eV_A"] > cfg.fmax,
    )
    return report


def local_relax(a, al, folder, calc, cfg, compare=False):
    validate(a)
    centres = np.atleast_1d(al).astype(int).tolist()
    # Union the moving cores and buffers without duplicating shared atoms.
    dist = np.full(len(a), np.inf)
    for centre in centres:
        np.minimum(dist, a.get_distances(centre, range(len(a)), mic=True), out=dist)
    active, included = masks(
        dist, fixed(a), cfg.radius, cfg.buffer, cfg.region == "crop"
    )
    cropped = dist <= cfg.radius + cfg.buffer
    if not active[centres].all():
        raise ValueError("Adsorbate centre cannot be fixed")
    ids = np.flatnonzero(included)
    # Keep the original cell including xy periodic images at a cell seam.
    part = a[ids]
    movable = active[ids]
    part.set_constraint(FixAtoms(mask=~movable))
    part.calc = calc
    report = {
        "centre_Al": centres[0] if len(centres) == 1 else centres,
        "centres": centres,
        "total": len(a),
        "evaluated": len(ids),
        "mobile": int(active.sum()),
        "global_indices": ids.tolist(),
        "mobile_indices": np.flatnonzero(active).tolist(),
        "region": cfg.region,
    }
    dump(folder / "region.json", report)
    snapshot(folder / "initial.xyz", a)
    snapshot(folder / "region_initial.xyz", part)
    if compare and calc is not None:
        report["before"] = compare_at(a, calc, active, cropped, al, cfg)
        dump(folder / "region.json", report)
    try:
        result = relax(part, calc, folder, cfg.fmax, cfg.steps)
    except (ValueError, RuntimeError, FloatingPointError):
        snapshot(folder / "failed_region.xyz", part)
        raise
    # Cropped total energies have no common reference between events.
    result.pop("energy_eV", None)
    a.positions[active] = part.positions[movable]
    a.calc = None
    a.info["status"] = "GEOMETRY_ONLY" if calc is None else "LOCAL_RELAXED"
    part.info["status"] = a.info["status"]
    snapshot(folder / "final.xyz", a)
    snapshot(folder / "region_final.xyz", part)
    validate(a)
    if compare and calc is not None:
        report["after"] = compare_at(a, calc, active, cropped, al, cfg)
    dump(folder / "region.json", report)
    dump(folder / "relax.json", result)
    report["fire_steps"] = result.get("steps", 0)
    return report
