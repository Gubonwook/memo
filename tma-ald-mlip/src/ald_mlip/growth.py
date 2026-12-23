"""Cycle driver for TMA/water deposition. Run with python -m ald_mlip.growth."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from .engine import simulate
from .tma_water import TMAWater, add_arguments, audit, check_arguments

__all__ = ["audit", "main", "parse", "run"]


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
    add_arguments(p.add_argument_group("TMA / H2O"))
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
        "sweeps",
        "patience",
        "steps",
        "fmax",
        "start_K",
        "end_K",
        "dt_fs",
    ):
        if getattr(cfg, k) == 0:
            p.error(f"{k} must be positive")
    check_arguments(p, cfg)
    if cfg.geometry_only and cfg.modal:
        p.error("--modal requires --model")
    return cfg


def run(cfg, *, process=None, study=None):
    """Preserve the original CLI, optionally inject a different process or study."""
    if process is None:
        process = TMAWater.from_config(cfg)
    return simulate(cfg, process, study=study)


def main(argv=None):
    run(parse(argv))


if __name__ == "__main__":
    main()
