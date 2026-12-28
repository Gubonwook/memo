"""CLI and diagnostic labels only. No cells, model loads or relaxations."""

import pytest

from ald_mlip.first_tma import classify
from ald_mlip.start import parse


def test_pair_defaults():
    cfg = parse(["--out", "preview", "--geometry-only"])
    assert (cfg.material, cfg.until, cfg.oxygen) == ("both", "adsorb", None)
    assert cfg.fix_bottom == 3.5
    assert not cfg.native and cfg.waters == 23


def test_specific_oxygen():
    cfg = parse(
        ["--out", "x", "--model", "model.pth", "--material", "SiO2", "--oxygen", "14"]
    )
    assert cfg.oxygen == 14 and cfg.material == "SiO2"


@pytest.mark.parametrize(
    "extra",
    [
        ["--geometry-only", "--oxygen", "14"],
        ["--geometry-only", "--until", "surface"],
        ["--geometry-only", "--until", "cycle"],
        ["--model", "model.pth", "--until", "build"],
        ["--geometry-only", "--distance", "nan"],
        ["--geometry-only", "--waters", "0"],
    ],
)
def test_reject_inconsistent_flags(extra):
    with pytest.raises(SystemExit):
        parse(["--out", "x", *extra])


@pytest.mark.parametrize(
    ("change", "label"),
    [
        ({}, "intact_contact"),
        ({"OH_retained": False}, "proton_moved"),
        ({"CH3_on_TMA": 2}, "ligand_changed"),
        ({"original_CH3_retained": False}, "ligand_changed"),
        ({"O_Al_A": 3.5}, "outside_target_contact"),
    ],
)
def test_contact_labels(change, label):
    d = {
        "OH_retained": True,
        "CH3_on_TMA": 3,
        "original_CH3_retained": True,
        "O_Al_A": 2.2,
    }
    assert classify(d | change) == label
