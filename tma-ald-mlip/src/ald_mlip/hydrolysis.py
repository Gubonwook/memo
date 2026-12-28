"""Ideal complete methyl hydrolysis with one joint relaxation delegated to the driver."""

import numpy as np

from .pulses import Rules, balanced, fits, fragment, inventory


def replace_all(a, rng, attempts=12):
    inv = inventory(a)
    if not inv.methyl or len(inv.methyl) != list(a.symbols).count("C"):
        raise ValueError(
            "Expected only Al-bound methyl carbon in the saturated snapshot"
        )
    drop = {i for c, (_, hs) in inv.methyl.items() for i in (c, *hs)}
    if drop & inv.locked or any(al in inv.locked for al, _ in inv.methyl.values()):
        raise ValueError("Cannot hydrolyze fixed ligands or fixed methyl-bearing Al")
    # Remove every outgoing methyl before testing orientations for new OH groups.
    base = a.copy()
    del base[sorted(drop)]
    order = sorted(inv.methyl)
    for _ in range(attempts):
        b = base.copy()
        events = []
        rng.shuffle(order)
        for c in order:
            al, _ = inv.methyl[c]
            for phi in rng.uniform(-np.pi, np.pi, 24):
                oh = fragment(a, "H2O", (c,), inv.methyl, phi)
                if fits(b, oh, 0, Rules().scale):
                    events.append(
                        {
                            "input_C": c,
                            "input_Al": al,
                            "output_Al": al - sum(i < al for i in drop),
                            "output_O": len(b),
                            "output_H": len(b) + 1,
                            "bridging": c in inv.bridges,
                            "phi_rad": float(phi),
                        }
                    )
                    b.extend(oh)
                    break
            else:
                break
        if len(events) == len(order):
            balanced(a, b, "H2O", len(events), len(events))
            return b, events
    raise RuntimeError(
        "Cannot place every OH without overlap. Inspect stage 1 before MD."
    )
