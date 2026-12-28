"""TMA / water process definition, including chemistry-specific diagnostics."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from ase.neighborlist import neighbor_list
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .exchange import check_exchange, exchange
from .opening import verify_openings
from .process import Step
from .pulses import (
    BONDS,
    Rules,
    balanced,
    condense,
    inventory,
    mobile,
    sites,
    sweep,
    validate,
)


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
        help_text = {
            "depth": "0 = local +z clearance, positive = legacy global depth in Å",
            "site_probe": "local vertical screening radius in Å",
            "exchange_weight": "DMA to MMA trial weight, 0 disables",
            "exchange_reach": "largest donor O to DMA Al separation in Å",
            "bridge_opening": "opt-in methyl transfer at exposed M-O-M bridges",
        }
        p.add_argument(
            "--" + key.replace("_", "-"),
            type=type(value),
            default=value,
            help=help_text.get(key),
        )


def check_arguments(p, cfg):
    if min(cfg.density, cfg.trials, cfg.scale) <= 0:
        p.error("--density, --trials and --scale must be positive")
    if max(cfg.pair_weight, cfg.condense, cfg.exchange_weight, cfg.bridge_opening) > 1:
        p.error("All reaction weights must be in [0,1]")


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
    inv = inventory(a)
    if len(inv.methyl) + len(inv.silicon_methyl) != list(a.symbols).count("C"):
        raise RuntimeError(
            "Unassigned carbon. Inspect CH3 dissociation or connectivity."
        )

    return inv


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
        "DMA_to_MMA",
        "CH4_follow_up",
        "OH_total",
        "OH_excluded",
        "OH_fixed",
        "OH_screened",
        "bridging_CH3",
        "Si_CH3",
        "bridge_openings",
        "added_O",
        "added_H",
        "net_O_per_Al",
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
        if not self.rules.bridge_opening and not any(sites(atoms, np.inf)):
            raise ValueError(
                "No top-face OH or Al-CH3. Check surface, constraints and --depth."
            )

    def propose(self, atoms, step, rng, budget, allow):
        if step.name == "condense":
            trial, events = condense(
                atoms, self.rules, rng, self.condensation, allow=allow
            )
            return trial, {
                "sites_before": len(sites(atoms, np.inf)[0]),
                "events": events,
            }
        return sweep(atoms, step.name, self.rules, rng, budget, allow=allow)

    @staticmethod
    def check_batch(atoms, events):
        verify_openings(atoms, events)

    def follow_up(self, atoms, step, rng, allow):
        if step.name == "TMA" and self.rules.exchange_weight:
            return exchange(atoms, self.rules, rng, allow)
        return None

    def verify(self, before, after, step, events):
        if step.name == "condense":
            balanced(after, before, "H2O", len(events), 0)
        else:
            local = [e for e in events if e.get("internal")]
            balanced(
                before,
                after,
                step.name,
                len(events) - len(local),
                sum(e["ch4"] for e in events),
            )
            check_exchange(after, local)

    @staticmethod
    def status(row):
        return (
            f"{row['cycle']:04} {row['phase']}: accepted={row['accepted']}, "
            f"CH4={row['CH4']}, OH={row['OH_candidates']}, "
            f"C={row['C_total']}, stop={row['stop']}"
        )

    def metrics(self, atoms, initial, cycle_start, phase, events, area):
        inv = inventory(atoms)
        oh, me = mobile(atoms, inv, self.rules.depth, self.rules.site_probe)
        unlocked = len(mobile(atoms, inv, np.inf)[0])
        secondary = sum(e.get("path") == "DMA_to_MMA" for e in events)
        symbols = list(atoms.symbols)
        delta = symbols.count("Al") - list(initial.symbols).count("Al")
        added = symbols.count("Al") - list(cycle_start.symbols).count("Al")
        methane = sum(e.get("ch4", 0) for e in events)
        return {
            "CH4": methane,
            "H2O_out": len(events) if phase == "condense" else 0,
            "paired_TMA": sum(e.get("path") == "direct_pair" for e in events),
            "DMA_to_MMA": secondary,
            "CH4_follow_up": secondary,
            "OH_total": len(inv.oh),
            "OH_excluded": len(inv.oh) - len(oh),
            "OH_fixed": len(inv.oh) - unlocked,
            "OH_screened": unlocked - len(oh),
            "bridging_CH3": len(inv.bridges),
            "Si_CH3": len(inv.silicon_methyl),
            "bridge_openings": sum(e.get("path") == "opening" for e in events),
            "added_O": symbols.count("O") - list(initial.symbols).count("O"),
            "added_H": symbols.count("H") - list(initial.symbols).count("H"),
            "net_O_per_Al": (symbols.count("O") - list(initial.symbols).count("O"))
            / delta
            if delta
            else None,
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
