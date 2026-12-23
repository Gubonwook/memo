from collections import Counter

import numpy as np
import pytest
from ase.constraints import FixAtoms

from ald_mlip.structures import (
    MATERIALS, assemble_adsorption, assemble_exchange_product,
    assert_balanced_reaction, build_methane, build_surface, build_tma, bulk_structure,
)
from ald_mlip.workflow import generate_inputs, load_xyz


@pytest.mark.parametrize("material,expected", [("Al2O3", {"Al": 12, "O": 18}),
                                             ("SiO2", {"Si": 3, "O": 6})])
def test_bulk_prototype_stoichiometry(material, expected):
    assert Counter(str(site.specie) for site in bulk_structure(material)) == expected


@pytest.mark.parametrize("material", MATERIALS)
def test_inputs_balanced_and_periodic(material):
    bare, surface = build_surface(material)
    tma, ch4 = build_tma(), build_methane()
    adduct, product = assemble_adsorption(surface, tma), assemble_exchange_product(surface, tma)
    assert Counter(surface.symbols) == Counter(bare.symbols) + Counter(O=1, H=2)
    assert surface.numbers.sum() % 2 == 0
    j, k = surface.info["partner_o_index"], surface.info["partner_h_index"]
    assert j < len(bare) and surface.symbols[j] == "O" and surface.symbols[k] == "H"
    assert surface.get_distance(j, k, mic=True) == pytest.approx(0.98)
    assert product.get_distance(j, k, mic=True) == pytest.approx(0.98)
    assert np.all(surface.pbc == [True, True, False])
    assert not tma.pbc.any() and not ch4.pbc.any()
    assert tma.get_chemical_formula() == "C3H9Al"
    assert ch4.get_chemical_formula() == "CH4"
    assert len(adduct) == len(surface) + len(tma)
    assert_balanced_reaction(surface, tma, product, ch4)
    assert any(isinstance(c, FixAtoms) for c in surface.constraints)
    o, h = surface.info["oh_o_index"], surface.info["oh_h_index"]
    assert surface.get_distance(o, h, mic=True) == pytest.approx(0.98, abs=1e-5)
    assert surface.get_distance(surface.info["oh_anchor_index"], o, mic=True) < 2.0


def test_extxyz_roundtrip_and_manifest(tmp_path):
    manifest = generate_inputs(tmp_path / "inputs")
    assert set(manifest["materials"]) == set(MATERIALS)
    surface = load_xyz(tmp_path / "inputs" / "Al2O3" / "surface_oh_initial.xyz")
    assert any(isinstance(c, FixAtoms) for c in surface.constraints)
    assert "oh_o_index" in surface.info and "oh_h_index" in surface.info
    assert len(surface) > 200
