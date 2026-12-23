"""Regression checks for local exchange, screening and dual metal contacts."""

import csv
import json
from collections import Counter

import numpy as np
import pytest
from ase import Atoms
from ase.constraints import FixAtoms
from ase.io import write

from ald_mlip.exchange import check_exchange, exchange
from ald_mlip.growth import audit, parse, run
from ald_mlip.opening import verify_openings
from ald_mlip.pulses import Rules, inventory, methyl, sites, sweep
from ald_mlip.tma_water import TMAWater


def two_sites():
    # One DMA plus one OH can span this periodic boundary.
    return Atoms(
        "AlOHAlOHO",
        positions=[
            [1.5, 5, 3],
            [1.5, 5, 4.82],
            [1.5, 5, 5.8],
            [10.5, 5, 3],
            [10.5, 5, 4.82],
            [10.5, 5, 5.8],
            [0, 5, 2],
        ],
        cell=[12, 12, 26],
        pbc=[True, True, False],
    )


def test_sequential_exchange_at_precursor_cap(tmp_path):
    slab = tmp_path / "input.xyz"
    write(slab, two_sites(), format="extxyz")
    out = tmp_path / "trace"
    run(
        parse(
            [
                str(slab),
                "--out",
                str(out),
                "--geometry-only",
                "--pair-weight",
                "0",
                "--max-tma",
                "1",
            ]
        )
    )
    with (out / "summary.csv").open() as f:
        _, tma, water = list(csv.DictReader(f))
    assert tma["accepted"] == tma["added_Al"] == "1"
    assert tma["CH4"] == "2" and tma["paired_TMA"] == "0"
    assert tma["DMA_to_MMA"] == tma["CH4_follow_up"] == "1"
    assert water["CH4"] == "1" and water["C_total"] == "0"
    assert water["added_O"] == "1" and water["added_H"] == "-1"
    r = json.loads((out / "0001_TMA/follow_up/events.json").read_text())
    assert len(r["events"]) == 1 and r["events"][0]["internal"]


def test_follow_up_guards_and_balance():
    rng = np.random.default_rng(0)
    a, _ = sweep(two_sites(), "TMA", Rules(pair_weight=0), rng, 1)
    b, r = exchange(a, Rules(), rng)
    assert len(r["events"]) == 1
    assert Counter(b.symbols) + Counter(C=1, H=4) == Counter(a.symbols)
    assert not exchange(b, Rules(), rng)[1]["events"]  # no third exchange
    assert not exchange(a, Rules(exchange_weight=0), rng)[1]["events"]
    assert not exchange(a, Rules(), rng, allow=lambda *args: False)[1]["events"]
    assert not exchange(a, Rules(exchange_reach=1), rng)[1]["events"]
    i, j, k = r["events"][0]["product_indices"]
    assert b.get_distance(i, j, mic=True) == pytest.approx(1.82)
    assert b.get_distance(i, k, mic=True) == pytest.approx(1.82)
    b.positions[i, 2] += 4
    with pytest.raises(RuntimeError, match="anchor"):
        check_exchange(b, r["events"])
    a.set_constraint(FixAtoms(indices=list(inventory(a).oh)))
    assert not exchange(a, Rules(), rng)[1]["events"]


def test_bridge_uses_nearest_al_and_unique_ligand():
    al = np.array([5.0, 5.0, 4.0])
    a = Atoms(
        "AlAlCH3",
        [al + [1.4, 0, 0.35], al, *methyl(al, np.array([0.0, 0.0, 1.0]), 0)],
        cell=[12, 12, 20],
        pbc=[True, True, False],
    )
    audit(a)
    inv = inventory(a)
    assert inv.bridges[2] == (1, 0)
    assert inv.methyl[2][0] == 1
    assert len(inv.methyl) == 1
    row = TMAWater().metrics(a, a, a, "start", [], 144)
    assert row["bridging_CH3"] == 1 and row["C_total"] == 1
    b, r = sweep(a, "H2O", Rules(), np.random.default_rng(8))
    assert r["ch4"] == 1 and "C" not in b.symbols


def test_exposed_low_terrace_and_periodic_shadow():
    a = two_sites()
    a.extend(Atoms("Al", [[7.0, 8.0, 12.0]]))
    assert len(sites(a)[0]) == 2
    assert not sites(a, 3)[0]
    a.positions[-1] = [13.5, 5, 11]
    assert set(sites(a)[0]) == {4}
    a.set_constraint(FixAtoms(indices=[5]))
    row = TMAWater().metrics(a, a, a, "start", [], 144)
    assert row["OH_total"] == row["OH_excluded"] == 2
    assert row["OH_screened"] == row["OH_fixed"] == 1
    assert row["OH_candidates"] == 0


@pytest.mark.parametrize("metal", ["Si", "Al"])
def test_dry_bridge_default_off_and_methyl_transfer(metal):
    a = Atoms(
        [metal, metal, "O", "O"],
        [[4.5, 5, 5], [7.5, 5, 5], [6, 5, 5.8], [6, 5, 4.2]],
        cell=[12, 12, 20],
        pbc=[True, True, False],
    )
    rng = np.random.default_rng(8)
    assert not sweep(a, "TMA", Rules(), rng)[1]["events"]
    rules = Rules(bridge_opening=1)
    b, r = sweep(a, "TMA", rules, rng)
    assert len(r["events"]) == 1 and r["ch4"] == 0
    assert Counter(b.symbols) == Counter(a.symbols) + Counter(Al=1, C=3, H=9)
    verify_openings(b, r["events"])
    audit(b)
    c, record = sweep(b, "H2O", rules, rng)
    audit(c)
    assert len(inventory(c).silicon_methyl) == int(metal == "Si")
    assert record["ch4"] == 3 - int(metal == "Si")
