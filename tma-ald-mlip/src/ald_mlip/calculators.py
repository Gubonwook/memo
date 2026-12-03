"""ASE calculator adapters. No trained weights are shipped with this repository."""

from __future__ import annotations


def make_calculator(backend: str, *, device: str = "cpu", model: str | None = None):
    """Create a model calculator; keep all energies on the *same* model backend."""
    if backend == "lj-test":
        # For CLI/geometry smoke tests ONLY: this is NOT an MLIP or chemical model.
        from ase.calculators.lj import LennardJones

        return LennardJones(epsilon=0.005, sigma=2.8, rc=8.0)

    if backend == "mace":
        try:
            from mace.calculators import mace_mp
        except ImportError as exc:
            raise RuntimeError("Install backend: pip install '.[mace]'") from exc
        return mace_mp(model=model or "medium-mpa-0", device=device,
                       default_dtype="float32", dispersion=False)

    if backend == "sevennet":
        try:
            from sevenn.calculator import SevenNetCalculator
        except ImportError as exc:
            raise RuntimeError("Install backend: pip install '.[sevennet]'") from exc
        return SevenNetCalculator(model=model or "7net-omni-i12", device=device, modal="mpa")

    if backend == "orb":
        try:
            from orb_models.forcefield import pretrained
            from orb_models.forcefield.inference.calculator import ORBCalculator
        except ImportError as exc:
            raise RuntimeError("Install backend: pip install '.[orb]'") from exc
        if model not in (None, "orb-v3-conservative-inf-omat"):
            raise ValueError("Supported ORB checkpoint: orb-v3-conservative-inf-omat")
        potential, adapter = pretrained.orb_v3_conservative_inf_omat(
            device=device, precision="float32-high")
        return ORBCalculator(potential, atoms_adapter=adapter, device=device)

    raise ValueError(f"Unknown calculator {backend!r}")

