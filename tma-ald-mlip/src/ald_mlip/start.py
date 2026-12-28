"""Debug first TMA contact on ideal hydroxylated oxide surfaces, one step at a time."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from .engine import dump, snapshot
from .first_tma import first_contact, relax_stage
from .pulses import Rules, inventory, mobile
from .slab import fixed
from .structures import MATERIALS
from .surface3nm import build_cell
from .tma_water import audit


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="New directory")
    p.add_argument("--material", choices=["both", *MATERIALS], default="both")
    p.add_argument("--until", choices=["build", "surface", "adsorb"], default="adsorb")
    backend = p.add_mutually_exclusive_group(required=True)
    backend.add_argument("--model", help="SevenNet model name or checkpoint")
    backend.add_argument(
        "--geometry-only", action="store_true", help="No energies or relaxation"
    )
    p.add_argument("--modal")
    p.add_argument("--device", default="cpu")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--waters", type=int, default=23, help="Dissociated H2O per slab")
    p.add_argument(
        "--thickness",
        type=float,
        default=10.0,
        help="Minimum requested oxide thickness in Å",
    )
    p.add_argument("--vacuum", type=float, default=40.0, help="Top vacuum in Å")
    p.add_argument(
        "--fix-bottom", type=float, default=3.5, help="Frozen thickness in Å"
    )
    p.add_argument(
        "--native", action="store_true", help="Preserve the unstrained oblique lattice"
    )
    p.add_argument(
        "--distance",
        type=float,
        default=2.65,
        help="Starting O to TMA Al distance in Å",
    )
    p.add_argument("--fmax", type=float, default=0.05)
    p.add_argument("--steps", type=int, default=600)
    p.add_argument(
        "--oxygen", type=int, help="0-based O index on one specific material"
    )
    cfg = p.parse_args(argv)
    for k, v in vars(cfg).items():
        if type(v) in (float, int) and (not np.isfinite(v) or v < 0):
            p.error(f"{k} must be nonnegative and finite")
    if not 1.65 <= cfg.distance <= 2.85:
        p.error("--distance must be 1.65–2.85 Å")
    if min(cfg.waters, cfg.steps, cfg.fmax, cfg.thickness) <= 0 or cfg.vacuum < 8:
        p.error("Use positive waters, steps, fmax, thickness and >=8 Å vacuum")
    if cfg.oxygen is not None and (cfg.material == "both" or cfg.until != "adsorb"):
        p.error("--oxygen requires one material and --until adsorb")
    if cfg.until == "build" and cfg.model:
        p.error("Use --geometry-only for build")
    if cfg.geometry_only and (cfg.modal or cfg.until == "surface"):
        p.error("--modal and --until surface require --model")
    return cfg


def _sites(slab):
    inv = inventory(slab)
    exposed, _ = mobile(slab, inv, radius=Rules().site_probe)
    return {
        "OH_total": len(inv.oh),
        "OH_accessible": len(exposed),
        "OH_excluded": len(inv.oh) - len(exposed),
        "terminal_O": sorted(
            o for o in exposed if len(inv.near[o]["Al"] | inv.near[o]["Si"]) == 1
        ),
    }


def _run_one(cfg, material, calc):
    folder = cfg.out / material
    folder.mkdir()
    slab, meta = build_cell(
        material,
        waters=cfg.waters,
        seed=cfg.seed,
        native=cfg.native,
        thickness=cfg.thickness,
        freeze=cfg.fix_bottom,
        vacuum=cfg.vacuum,
    )
    area = float(np.linalg.norm(np.cross(*slab.cell[:2])))
    sites = _sites(slab)
    meta.update(
        material=material,
        cell=slab.cell.array.tolist(),
        area_A2=area,
        atoms=len(slab),
        fixed=len(fixed(slab)),
        OH_nm2=sites["OH_total"] * 100 / area,
        seed=cfg.seed,
        **sites,
    )
    dump(folder / "cell.json", meta)
    snapshot(folder / "surface.xyz", slab)
    row = {
        "material": material,
        "mode": "geometry" if calc is None else "SevenNet",
        "stage": cfg.until,
        "area_A2": area,
        "initial_atoms": len(slab),
        "initial_OH_nm2": meta["OH_nm2"],
        "initial_accessible": sites["OH_accessible"],
    }
    if cfg.until == "build":
        return row
    e_surface = relax_stage(slab, folder / "01_surface", calc, cfg)
    audit(slab)
    current = _sites(slab)
    dump(folder / "01_surface" / "sites.json", current)
    row.update(
        OH_total=current["OH_total"],
        OH_accessible=current["OH_accessible"],
        terminal=len(current["terminal_O"]),
    )
    if cfg.until == "surface":
        return row
    row.update(first_contact(slab, calc, cfg, folder, current["terminal_O"], e_surface))
    return row


def main(argv=None):
    cfg = parse(argv)
    cfg.out.mkdir(parents=True, exist_ok=False)
    dump(cfg.out / "config.json", vars(cfg))
    calc = None
    if cfg.model:
        from sevenn.calculator import SevenNetCalculator

        opts = {"modal": cfg.modal} if cfg.modal else {}
        calc = SevenNetCalculator(model=cfg.model, device=cfg.device, **opts)
    rows = []
    failed = {}
    for material in MATERIALS if cfg.material == "both" else [cfg.material]:
        try:
            row = _run_one(cfg, material, calc)
            rows.append(row)
            print(json.dumps(row), flush=True)
        except (RuntimeError, ValueError, FloatingPointError) as exc:
            failed[material] = str(exc)
            dump(cfg.out / "failures.json", failed)
            print(f"{material}: {exc}", flush=True)
    if rows:
        with (cfg.out / "comparison.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    if failed:
        raise RuntimeError(f"Incomplete comparison. See {cfg.out / 'failures.json'}")


if __name__ == "__main__":
    main()
