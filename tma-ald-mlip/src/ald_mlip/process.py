"""Small extension points shared by the cycle driver and chemistry modules."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ase import Atoms
from numpy.random import Generator

# Site IDs always refer to the snapshot before the current pass.
SiteFilter = Callable[[Atoms, tuple[int, ...]], bool]


@dataclass(frozen=True)
class Step:
    name: str
    limit: int | None = None
    single_pass: bool = False


class Process(Protocol):
    """Independent of the calculator. All structures are ASE Atoms."""

    name: str

    def steps(self, cycle: int) -> Sequence[Step]:
        """Ordered half-cycles or other reaction steps for this cycle."""
        ...

    def validate(self, atoms: Atoms) -> None:
        """Check geometry and supported elements, also during MD."""
        ...

    def audit(self, atoms: Atoms) -> None:
        """Check connectivity/ligands at relaxed endpoints."""
        ...

    def check_start(self, atoms: Atoms) -> None:
        """Check prerequisites for this chemistry on the starting surface."""
        ...

    def propose(
        self,
        atoms: Atoms,
        step: Step,
        rng: Generator,
        budget: int | None,
        allow: SiteFilter | None,
    ) -> tuple[Atoms, dict]:
        """Return a new structure and a JSON record with sites_before and events."""
        ...

    def verify(
        self, before: Atoms, after: Atoms, step: Step, events: list[dict]
    ) -> None:
        """Enforce whole-step stoichiometry including inlet and outlet species."""
        ...

    def metrics(
        self,
        atoms: Atoms,
        initial: Atoms,
        cycle_start: Atoms,
        phase: str,
        events: list[dict],
        area: float,
    ) -> dict:
        """Return a fixed set of chemistry-specific CSV fields, area in Å²."""
        ...


class Study:
    """Optional site policy and readout. Default behavior accepts all sites."""

    def allow(self, cycle: int, phase: str, atoms: Atoms, ids: tuple[int, ...]) -> bool:
        """Read-only input. Called once per candidate, before orientation trials."""
        return True

    def observe(self, atoms: Atoms, row: dict, folder: Path) -> None:
        """Receive independent copies of the completed stage structure and CSV row."""
