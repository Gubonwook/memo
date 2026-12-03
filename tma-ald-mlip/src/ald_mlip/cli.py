"""Command-line interface for the five ordered phases of the TMA/oxide workflow."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .workflow import (
    analyze, assemble_complexes, generate_inputs, relax_complexes, relax_references,
)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="TMA + OH/Al2O3, OH/SiO2 MLIP workflow")
    cmds = parser.add_subparsers(dest="command", required=True)
    make = cmds.add_parser("generate", help="Generate unrelaxed crystal, OH, TMA, CH4 inputs")
    make.add_argument("--out", type=Path, default=Path("examples"))
    make.add_argument("--repeat", type=int, default=2, help="lateral repetition, >=2")

    refs = cmds.add_parser("relax-refs", help="Relax OH surfaces and gas-phase TMA/CH4")
    refs.add_argument("--inputs", type=Path, default=Path("examples"))
    refs.add_argument("--work", type=Path, default=Path("work/mace"))
    refs.add_argument("--backend", choices=["mace", "sevennet", "orb", "lj-test"],
                      default="mace")
    refs.add_argument("--model", default=None)
    refs.add_argument("--device", default="cpu")
    refs.add_argument("--fmax", type=float, default=0.05)
    refs.add_argument("--steps", type=int, default=600)

    ass = cmds.add_parser("assemble", help="Build TMA adduct/product from relaxed references")
    ass.add_argument("--work", type=Path, default=Path("work/mace"))

    comp = cmds.add_parser("relax-complexes", help="Relax precursor and ligand-exchange product")
    comp.add_argument("--work", type=Path, default=Path("work/mace"))
    comp.add_argument("--device", default="cpu")
    comp.add_argument("--fmax", type=float, default=0.05)
    comp.add_argument("--steps", type=int, default=600)

    analysis = cmds.add_parser("analyze", help="Energy-cycle arithmetic and convergence checks")
    analysis.add_argument("--work", type=Path, default=Path("work/mace"))

    args = parser.parse_args(argv)
    if args.command == "generate":
        result = generate_inputs(args.out, repeat=args.repeat)
    elif args.command == "relax-refs":
        result = relax_references(args.inputs, args.work, backend=args.backend,
                                  model=args.model, device=args.device,
                                  fmax=args.fmax, steps=args.steps)
    elif args.command == "assemble":
        result = assemble_complexes(args.work)
    elif args.command == "relax-complexes":
        result = relax_complexes(args.work, device=args.device,
                                 fmax=args.fmax, steps=args.steps)
    elif args.command == "analyze":
        result = analyze(args.work)
    else:
        raise AssertionError(args.command)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

