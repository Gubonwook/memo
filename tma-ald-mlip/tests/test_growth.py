"""Rule regression, including a skewed-cell multi-cycle fixture."""

import csv
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from ase import Atoms
from ase.calculators.calculator import Calculator, all_changes
from ase.constraints import FixAtoms
from ase.io import read

from ald_mlip.dynamics import ramp, relax
from ald_mlip.growth import audit, parse, run
from ald_mlip.pulses import (
    Rules,
    balanced,
    condense,
    fits,
    fixed,
    sites,
    sweep,
    validate,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
MINI = EXAMPLES / "SiO2/isolated_silanol_test.xyz"
SLAB = EXAMPLES / "Al2O3/multi_oh.xyz"


def test_one_then_two_methanes():
    a = read(MINI)
    rng = np.random.default_rng(5)
    b, r = sweep(a, "TMA", Rules(), rng)
    assert r["ch4"] == 1 and len(sites(b, 3)[1]) == 2
    c, r = sweep(b, "H2O", Rules(), rng)
    assert r["ch4"] == 2 and len(sites(c, 3)[0]) == 2
    assert Counter(c.symbols) - Counter(a.symbols) == Counter(Al=1, O=2, H=1)
    np.testing.assert_allclose(
        a.positions[sorted(fixed(a))], c.positions[sorted(fixed(c))]
    )
    with pytest.raises(RuntimeError, match="imbalance"):
        balanced(a, b, "TMA", 1, 2)


def two_oh():
    return Atoms(
        "AlOHAlOH",
        positions=[[x, 5, z] for x in (1.5, 10.5) for z in (3.0, 4.82, 5.8)],
        cell=[12, 12, 26],
        pbc=[True, True, False],
    )


def test_across_seam_paired_mma_and_water():
    a = two_oh()
    rng = np.random.default_rng(10)
    b, r = sweep(a, "TMA", Rules(pair_weight=1), rng)
    assert len(r["events"]) == 1 and r["ch4"] == 2
    assert list(b.symbols).count("C") == 1
    audit(b)
    c, r = sweep(b, "H2O", Rules(), rng)
    assert r["ch4"] == 1 and "C" not in c.symbols
    audit(c)


def test_optional_water_loss():
    a = two_oh()
    b, events = condense(a, Rules(), np.random.default_rng(2), 1)
    assert len(events) == 1 and Counter(b.symbols) == Counter(Al=2, O=1)
    audit(b)
    assert b.get_distance(0, 2, mic=True) == pytest.approx(1.82)
    assert b.get_distance(1, 2, mic=True) == pytest.approx(1.82)


def test_skew_cell_and_clearance():
    a = read(SLAB)
    assert len(sites(a, 3)[0]) == 8
    frag = Atoms("O", [a.positions[-1] + a.cell[1]])
    assert not fits(a, frag, 0, 0.88)
    frag.positions[0, 2] -= 5
    assert not fits(a, frag, 1, 0.88)
    a.pbc = True
    with pytest.raises(ValueError, match="periodic"):
        validate(a)


def test_molecular_water_and_fixed_oh_excluded():
    a = read(MINI)
    a.extend(Atoms("H", [a.positions[1] + [0.98, 0, 0]]))
    assert sites(a, 3) == ({}, {})
    a = read(MINI)
    a.set_constraint(FixAtoms(indices=[1, 3, 5, 7]))
    assert not sites(a, 3)[0]


def test_detachment_fails():
    a = read(MINI)
    a.positions[2, 2] += 3.0
    with pytest.raises(RuntimeError, match="components"):
        audit(a)


def test_two_cycles_and_output_guard(tmp_path):
    dest = tmp_path / "two"
    cfg = parse([str(SLAB), "--out", str(dest), "--geometry-only", "--cycles", "2"])
    final = run(cfg)
    with (dest / "summary.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["phase"] for r in rows] == ["start", "TMA", "H2O", "TMA", "H2O"]
    n = int(rows[-1]["added_Al"])
    assert (
        n > 0 and sum(int(r["CH4"]) for r in rows) + int(rows[-1]["C_total"]) == 3 * n
    )
    assert sum(
        float(r["cycle_Al_equiv_A"]) for r in rows if r["phase"] == "H2O"
    ) == pytest.approx(float(rows[-1]["cumulative_Al_equiv_A"]))
    assert fixed(read(dest / "final.xyz")) == fixed(final)
    with pytest.raises(FileExistsError):
        run(cfg)


def test_event_cap_retains_methyl(tmp_path):
    dest = tmp_path / "cap"
    args = [str(MINI), "--geometry-only", "--max-water", "1", "--out"]
    a = run(parse([*args, str(dest)]))
    assert len(sites(a, 3)[1]) == 1
    b = run(parse([*args, str(tmp_path / "repeat")]))
    np.testing.assert_allclose(a.positions, b.positions)
    assert "event_cap" in (dest / "summary.csv").read_text()


class UniformForce(Calculator):
    implemented_properties = ("forces", "energy")

    def calculate(self, atoms=None, properties=None, system_changes=all_changes):
        super().calculate(atoms, properties, system_changes)
        self.results = {"energy": 0.0, "forces": np.ones_like(atoms.positions)}


def test_abort_nonconverged(tmp_path):
    with pytest.raises(RuntimeError, match="Relaxation failed"):
        relax(read(MINI), UniformForce(), tmp_path, 0.01, 1)
    assert (tmp_path / "unconverged.xyz").exists()


def test_ramp_freezes_substrate_and_records_targets(tmp_path):
    a = read(MINI)
    orig = a.positions.copy()
    a.calc = UniformForce()
    stats = ramp(a, tmp_path, np.random.default_rng(3), 300, 473, 0.25, 3, 2)
    assert stats["md_steps"] == 5
    frozen = sorted(fixed(a))
    np.testing.assert_allclose(a.positions[frozen], orig[frozen])
    trace = np.loadtxt(tmp_path / "temperature.csv", delimiter=",", skiprows=1)
    assert list(trace[-3:, 1]) == [473] * 3
    assert not a.has("momenta")
