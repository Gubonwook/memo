"""Check the extension boundaries without introducing another chemistry."""

import csv
import json
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.io import read, write

from ald_mlip.growth import parse, run
from ald_mlip.process import Step, Study
from ald_mlip.pulses import Rules, sweep
from ald_mlip.slab import validate_slab

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
MINI = EXAMPLES / "SiO2/isolated_silanol_test.xyz"
SLAB = EXAMPLES / "Al2O3/multi_oh.xyz"


def preview(path, folder):
    return parse([str(path), "--out", str(folder), "--geometry-only", "--cycles", "2"])


def test_noop_study_preserves_default_trials(tmp_path):
    baseline = tmp_path / "base"
    hooked = tmp_path / "hooked"
    run(preview(SLAB, baseline))
    run(preview(SLAB, hooked), study=Study())
    for name in [
        "summary.csv",
        "final.xyz",
        "0001_TMA/checkpoint.xyz",
        "0002_H2O/checkpoint.xyz",
    ]:
        assert (baseline / name).read_bytes() == (hooked / name).read_bytes()


def test_stage_filter_and_observation(tmp_path):
    class RejectFirst(Study):
        def allow(self, cycle, phase, atoms, ids):
            if phase == "TMA":
                assert all(atoms.symbols[i] == "O" for i in ids)
                return cycle > 1
            return True

        def observe(self, atoms, row, folder):
            (folder / "count.txt").write_text(str(len(atoms)))
            # Observer changes must not affect a later reaction.
            atoms.positions[:] = np.nan
            row.clear()

    a = run(preview(MINI, tmp_path / "run"), study=RejectFirst())
    assert list(a.symbols).count("Al") == 1 and "C" not in a.symbols
    assert np.isfinite(a.positions).all()
    assert (tmp_path / "run/0001_TMA/count.txt").read_text() == "9"
    record = json.loads((tmp_path / "run/0001_TMA/pass_01/events.json").read_text())
    assert record["excluded"] == 1 and record["blocked"] == 0
    with (tmp_path / "run/summary.csv").open() as stream:
        assert [r["accepted"] for r in csv.DictReader(stream)] == [
            "0",
            "0",
            "0",
            "1",
            "2",
        ]


def test_filter_sees_both_anchors_and_individual_sites():
    a = Atoms(
        "AlOHAlOH",
        positions=[[x, 5, z] for x in (1.5, 10.5) for z in (3.0, 4.82, 5.8)],
        cell=[12, 12, 26],
        pbc=[True, True, False],
    )
    seen = []

    def filter_sites(atoms, ids):
        seen.append(ids)
        return all(i != 1 for i in ids)

    _, r = sweep(
        a, "TMA", Rules(pair_weight=1), np.random.default_rng(6), allow=filter_sites
    )
    assert (1, 4) in seen
    assert [e["sites"] for e in r["events"]] == [[4]]


def test_engine_does_not_assume_a_metal_or_two_pulses(tmp_path):
    class Probe:
        # Synthetic no-op process to check only the API contract.
        name = "probe"
        validate = staticmethod(validate_slab)
        audit = staticmethod(validate_slab)
        check_start = staticmethod(validate_slab)

        def steps(self, cycle):
            return [Step(f"inspect_{cycle}", single_pass=True)]

        def propose(self, atoms, step, rng, budget, allow):
            return atoms.copy(), {"events": [], "sites_before": 0}

        def verify(self, before, after, step, events):
            assert before == after and not events

        def metrics(self, atoms, initial, cycle_start, phase, events, area):
            return {"atom_count": len(atoms)}

    path = tmp_path / "probe.xyz"
    write(
        path,
        Atoms("He", positions=[[1, 1, 4]], cell=[10, 10, 20], pbc=[True, True, False]),
        format="extxyz",
    )
    run(preview(path, tmp_path / "custom"), process=Probe())
    with (tmp_path / "custom/summary.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert [r["phase"] for r in rows] == ["start", "inspect_1", "inspect_2"]
    assert all(r["atom_count"] == "1" and "added_Al" not in r for r in rows)
    assert read(tmp_path / "custom/final.xyz").symbols[0] == "He"
