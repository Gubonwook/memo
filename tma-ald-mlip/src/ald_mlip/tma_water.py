"""TMA / water process definition, including chemistry-specific diagnostics."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from ase.neighborlist import neighbor_list
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .process import Step
from .pulses import BONDS, Rules, balanced, condense, sites, sweep, validate


def add_arguments(p):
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


def check_arguments(p, cfg):
    if min(cfg.density, cfg.trials, cfg.scale) <= 0:
        p.error("--density, --trials and --scale must be positive")
    if max(cfg.pair_weight, cfg.condense) > 1:
        p.error("--pair-weight and --condense must be in [0,1]")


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


@dataclass(frozen=True)
class TMAWater:
    rules: Rules = field(default_factory=Rules)
    max_tma: int | None = None
    max_water: int | None = None
    condensation: float = 0.0
    density: float = 3.0
    name = "TMA-H2O"
    # Keep the CSV column order used by existing TMA analyses.
    columns = (
        "cycle",
        "phase",
        "mode",
        "accepted",
        "CH4",
        "H2O_out",
        "paired_TMA",
        "stop",
        "area_A2",
        "OH_candidates",
        "OH_nm2",
        "methyl_candidates",
        "C_total",
        "added_Al",
        "delta_mass_ng_cm2",
        "cycle_Al_equiv_A",
        "cumulative_Al_equiv_A",
        "slab_energy_eV",
    )
    validate = staticmethod(validate)
    audit = staticmethod(audit)

    @classmethod
    def from_config(cls, cfg):
        rules = Rules(**{k: getattr(cfg, k) for k in vars(Rules())})
        return cls(rules, cfg.max_tma, cfg.max_water, cfg.condense, cfg.density)

    def steps(self, cycle):
        steps = [Step("TMA", self.max_tma), Step("H2O", self.max_water)]
        if self.condensation:
            steps.append(Step("condense", single_pass=True))
        return steps

    def check_start(self, atoms):
        if not any(sites(atoms, self.rules.depth)):
            raise ValueError(
                "No top-face OH or Al-CH3. Check surface, constraints and --depth."
            )

    def propose(self, atoms, step, rng, budget, allow):
        if step.name == "condense":
            trial, events = condense(
                atoms, self.rules, rng, self.condensation, allow=allow
            )
            return trial, {
                "sites_before": len(sites(atoms, self.rules.depth)[0]),
                "events": events,
            }
        return sweep(atoms, step.name, self.rules, rng, budget, allow=allow)

    def verify(self, before, after, step, events):
        if step.name == "condense":
            balanced(after, before, "H2O", len(events), 0)
        else:
            balanced(
                before, after, step.name, len(events), sum(e["ch4"] for e in events)
            )

    @staticmethod
    def status(row):
        return (
            f"{row['cycle']:04} {row['phase']}: accepted={row['accepted']}, "
            f"CH4={row['CH4']}, OH={row['OH_candidates']}, "
            f"C={row['C_total']}, stop={row['stop']}"
        )

    def metrics(self, atoms, initial, cycle_start, phase, events, area):
        oh, me = sites(atoms, self.rules.depth)
        symbols = list(atoms.symbols)
        delta = symbols.count("Al") - list(initial.symbols).count("Al")
        added = symbols.count("Al") - list(cycle_start.symbols).count("Al")
        methane = sum(e.get("ch4", 0) for e in events)
        return {
            "CH4": methane,
            "H2O_out": len(events) if phase == "condense" else 0,
            "paired_TMA": methane - len(events) if phase == "TMA" else 0,
            "OH_candidates": len(oh),
            "OH_nm2": len(oh) * 100 / area,
            "methyl_candidates": len(me),
            "C_total": symbols.count("C"),
            "added_Al": delta,
            "cycle_Al_equiv_A": added * 50.980 * 1.660539067 / (area * self.density),
            "cumulative_Al_equiv_A": delta
            * 50.980
            * 1.660539067
            / (area * self.density),
        }
