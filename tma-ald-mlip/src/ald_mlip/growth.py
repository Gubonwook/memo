"""Cycle driver for TMA/water deposition. Run with python -m ald_mlip.growth."""

from __future__ import annotations

import argparse
import csv
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
from ase.constraints import FixAtoms
from ase.io import read, write
from ase.neighborlist import neighbor_list
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .dynamics import ramp, relax
from .pulses import BONDS, Rules, balanced, condense, fixed, sites, sweep, validate


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("slab", type=Path, help="ASE-readable +z slab (extxyz recommended)")
    p.add_argument("--out", required=True, type=Path, help="new directory")
    backend = p.add_mutually_exclusive_group(required=True)
    backend.add_argument("--model", help="SevenNet model name or local checkpoint")
    backend.add_argument(
        "--geometry-only", action="store_true", help="no MLIP, relaxation or MD"
    )
    p.add_argument("--modal", help="explicit modality for multi-fidelity checkpoints")
    p.add_argument("--device", default="cpu")
    p.add_argument("--cycles", type=int, default=1)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument(
        "--fix-bottom", type=float, default=0.0, help="additional fixed thickness in Å"
    )
    p.add_argument(
        "--xy-only", action="store_true", help="explicitly change PBC to T T F"
    )
    p.add_argument(
        "--sweeps", type=int, default=6, help="maximum passes per half-cycle"
    )
    p.add_argument(
        "--patience", type=int, default=2, help="empty passes before stopping"
    )
    p.add_argument("--max-tma", type=int, help="accepted TMA cap per cycle")
    p.add_argument("--max-water", type=int, help="accepted H2O cap per cycle")
    p.add_argument(
        "--condense",
        type=float,
        default=0.0,
        help="optional post-water Al-OH pair trial weight (0-1)",
    )
    p.add_argument(
        "--density",
        type=float,
        default=3.0,
        help="assumed mass density for Al-equivalent thickness (g/cm3)",
    )
    defaults = Rules()
    for key, value in vars(defaults).items():
        p.add_argument("--" + key.replace("_", "-"), type=type(value), default=value)
    p.add_argument("--fmax", type=float, default=0.05)
    p.add_argument(
        "--steps", type=int, default=600, help="FIRE step limit per relaxation"
    )
    p.add_argument("--start-K", type=float, default=300.0)
    p.add_argument("--end-K", type=float, default=473.0)
    p.add_argument("--dt-fs", type=float, default=0.25)
    p.add_argument("--ramp", type=int, default=200, help="MD ramp steps, 0 disables MD")
    p.add_argument(
        "--hold", type=int, default=200, help="additional MD steps at end temperature"
    )
    cfg = p.parse_args(argv)
    for k, v in vars(cfg).items():
        if type(v) in (float, int) and (not np.isfinite(v) or v < 0):
            p.error(f"{k} must be nonnegative and finite")
    for k in (
        "cycles",
        "density",
        "sweeps",
        "patience",
        "trials",
        "scale",
        "steps",
        "fmax",
        "start_K",
        "end_K",
        "dt_fs",
    ):
        if getattr(cfg, k) == 0:
            p.error(f"{k} must be positive")
    if max(cfg.pair_weight, cfg.condense) > 1:
        p.error("--pair-weight and --condense must be in [0,1]")
    if cfg.geometry_only and cfg.modal:
        p.error("--modal requires --model")
    return cfg


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str, allow_nan=False) + "\n")


def snapshot(path, a):
    write(path, a, format="extxyz", write_results=False)


def audit(a):
    # Connectivity is a diagnostic on relaxed endpoints, not a bond-order model.
    validate(a)
    i, j = neighbor_list("ij", a, BONDS)
    graph = coo_matrix((np.ones(len(i)), (i, j)), shape=(len(a), len(a)))
    components = connected_components(graph, directed=False, return_labels=False)
    if components != 1:
        raise RuntimeError(
            f"Found {components} components. Inspect detached fragments or bond cutoffs."
        )
    _, all_me = sites(a, np.inf)
    if len(all_me) != list(a.symbols).count("C"):
        raise RuntimeError(
            "Unassigned carbon. Inspect CH3 dissociation, bridging or fixed C/H."
        )


def load_slab(cfg):
    a = read(cfg.slab, index=-1)
    if cfg.xy_only:
        a.pbc = [True, True, False]
    a.calc = None
    a.info.clear()
    a.set_momenta(None)
    if cfg.fix_bottom > 0:
        z = a.positions[:, 2]
        locked = fixed(a) | set(np.flatnonzero(z <= z.min() + cfg.fix_bottom))
        a.set_constraint(FixAtoms(indices=sorted(locked)))
    validate(a)
    return a


def endpoint(a, folder, calc, cfg):
    snapshot(folder / "initial.xyz", a)
    validate(a)
    result = relax(a, calc, folder, cfg.fmax, cfg.steps)
    snapshot(folder / "final.xyz", a)
    audit(a)
    return result


def pulse(a, kind, folder, calc, cfg, rules, rng):
    before = a.copy()
    cap = cfg.max_tma if kind == "TMA" else cfg.max_water
    total = methane = empty = paired = 0
    stop = "sweep_limit"
    folder.mkdir()
    for step in range(1, cfg.sweeps + 1):
        if total == cap:
            stop = "event_cap"
            break
        trial, record = sweep(a, kind, rules, rng, None if cap is None else cap - total)
        dest = folder / f"pass_{step:02}"
        dest.mkdir()
        dump(dest / "events.json", record)
        n = len(record["events"])
        if n:
            result = endpoint(trial, dest, calc, cfg)
            dump(dest / "relax.json", result)
            a = trial
            empty = 0
            total += n
            methane += record["ch4"]
            paired += record["ch4"] - n
        else:
            empty += 1
        if total == cap:
            stop = "event_cap"
            break
        if record["sites_before"] == 0:
            stop = "no_candidates"
            break
        if empty >= cfg.patience:
            stop = "no_fit"
            break
    balanced(before, a, kind, total, methane)
    return a, {"accepted": total, "CH4": methane, "paired_TMA": paired, "stop": stop}


def run(cfg):
    a = load_slab(cfg)
    rules = Rules(**{k: getattr(cfg, k) for k in vars(Rules())})
    rng, md_rng = [
        np.random.default_rng(s) for s in np.random.SeedSequence(cfg.seed).spawn(2)
    ]
    out = cfg.out
    out.mkdir(parents=True, exist_ok=False)
    calc = None
    if cfg.model:
        from sevenn.calculator import SevenNetCalculator

        opts = {"modal": cfg.modal} if cfg.modal else {}
        calc = SevenNetCalculator(model=cfg.model, device=cfg.device, **opts)
    packages = ["ase", "numpy", "scipy"] + (
        ["sevenn", "torch"] if calc is not None else []
    )
    dump(
        out / "settings.json",
        dict(vars(cfg), versions={p: version(p) for p in packages}),
    )
    area = float(np.linalg.norm(np.cross(*a.cell[:2])))
    mass = a.get_masses().sum()
    a0 = list(a.symbols).count("Al")
    base = out / "0000_start"
    base.mkdir()
    dump(base / "relax.json", endpoint(a, base, calc, cfg))

    def report(
        cycle, phase, folder, *, accepted=0, CH4=0, paired_TMA=0, H2O_out=0, stop="-"
    ):
        nonlocal mass
        snapshot(folder / "checkpoint.xyz", a)
        oh, me = sites(a, cfg.depth)
        symbols = list(a.symbols)
        delta_al = symbols.count("Al") - a0
        current = a.get_masses().sum()
        row = {
            "cycle": cycle,
            "phase": phase,
            "mode": "geometry" if calc is None else "SevenNet",
            "accepted": accepted,
            "CH4": CH4,
            "H2O_out": H2O_out,
            "paired_TMA": paired_TMA,
            "stop": stop,
            "area_A2": area,
            "OH_candidates": len(oh),
            "OH_nm2": len(oh) * 100 / area,
            "methyl_candidates": len(me),
            "C_total": symbols.count("C"),
            "added_Al": delta_al,
            "delta_mass_ng_cm2": (current - mass) * 16.60539067 / area,
            "cycle_Al_equiv_A": (delta_al - cycle_start)
            * 50.980
            * 1.660539067
            / (area * cfg.density),
            "cumulative_Al_equiv_A": delta_al
            * 50.980
            * 1.660539067
            / (area * cfg.density),
            "slab_energy_eV": None if calc is None else float(a.get_potential_energy()),
        }
        mass = current
        with (out / "summary.csv").open("a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            if phase == "start":
                writer.writeheader()
            writer.writerow(row)
        print(
            f"{cycle:04} {phase}: accepted={accepted}, CH4={CH4}, OH={len(oh)}, C={symbols.count('C')}, stop={stop}",
            flush=True,
        )

    cycle_start = 0
    report(0, "start", base)
    if not any(sites(a, cfg.depth)):
        raise ValueError(
            "No top-face OH or Al-CH3. Check surface, constraints and --depth."
        )
    for cycle in range(1, cfg.cycles + 1):
        cycle_start = list(a.symbols).count("Al") - a0
        for kind in ("TMA", "H2O"):
            folder = out / f"{cycle:04}_{kind}"
            a, stats = pulse(a, kind, folder, calc, cfg, rules, rng)
            report(cycle, kind, folder, **stats)
        if cfg.condense:
            folder = out / f"{cycle:04}_condense"
            folder.mkdir()
            trial, bridges = condense(a, rules, rng, cfg.condense)
            dump(folder / "events.json", bridges)
            if bridges:
                dump(folder / "relax.json", endpoint(trial, folder, calc, cfg))
                a = trial
            report(cycle, "condense", folder, H2O_out=len(bridges))
        if calc is not None and cfg.ramp:
            folder = out / f"{cycle:04}_MD"
            folder.mkdir()
            stats = ramp(
                a, folder, md_rng, cfg.start_K, cfg.end_K, cfg.dt_fs, cfg.ramp, cfg.hold
            )
            stats.update(endpoint(a, folder, calc, cfg))
            dump(folder / "md_relax.json", stats)
            report(cycle, "MD", folder)
    snapshot(out / "final.xyz", a)
    return a


def main(argv=None):
    run(parse(argv))


if __name__ == "__main__":
    main()
