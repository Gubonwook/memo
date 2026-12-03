import pytest

from ald_mlip.workflow import _write_json, analyze


def test_energy_arithmetic_and_cycle(tmp_path):
    converged = lambda e: {"energy_ev": e, "converged": True}
    refs = {"calculator": {"backend": "mace", "model": "medium-mpa-0"},
            "gas": {"tma": converged(-12), "ch4": converged(-8)},
            "materials": {m: {"surface": converged(-100)} for m in ("Al2O3", "SiO2")}}
    comp = {m: {"tma_adduct": converged(-114), "mma_product": converged(-108)}
            for m in ("Al2O3", "SiO2")}
    _write_json(tmp_path / "references.json", refs)
    _write_json(tmp_path / "complexes.json", comp)
    out = analyze(tmp_path)
    for values in out["surfaces"].values():
        assert values["adsorption_ev"] == -2
        assert values["ligand_exchange_from_adduct_ev"] == -2
        assert values["overall_exchange_ev"] == -4
        assert values["energy_cycle_residual_ev"] == 0


def test_fake_calculator_cannot_generate_report(tmp_path):
    _write_json(tmp_path / "references.json", {"calculator": {"backend": "lj-test"},
                 "gas": {"tma": {"converged": True}, "ch4": {"converged": True}}})
    _write_json(tmp_path / "complexes.json", {})
    with pytest.raises(ValueError, match="non-physical"):
        analyze(tmp_path)
