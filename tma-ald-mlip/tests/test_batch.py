"""Check batch selection, indexing and paired routing with mock data only."""

import csv
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from ald_mlip import incoming, step


def test_sequential_by_default_and_auto_on_comparison():
    args = ["a.xyz", "--out", "dest", "--geometry-only"]
    assert step.parse(["saturate", *args]).batch_size == 1
    assert step.parse(["compare", *args]).batch_size == 0
    assert step.parse(["saturate", *args, "--batch-size", "0"]).batch_size == 0
    with pytest.raises(SystemExit):
        step.parse(["compare", *args, "--batch-size", "1"])


def test_clearance_rejects_nearby_periodic_images():
    cell = np.array([[30.0, 0.0, 0.0], [3.0, 30.0, 0.0], [0.0, 0.0, 50.0]])

    def ok(p):
        return incoming.separated(
            np.array(p), [[0.0, 0.0, 0.0]], cell, [True, True, False], 10.0
        )

    assert not ok([29.9, 0.0, 0.0])
    assert not ok([3.0, 29.9, 0.0])
    assert not ok([10.0, 0.0, 0.0])
    assert ok([11.0, 12.0, 0.0])


def test_batch_remaps_all_anchors(monkeypatch):
    a = MagicMock()
    b = a.copy.return_value
    b.__len__.return_value = 20
    events = [{"sites": [12], "H": 13}, {"sites": [2], "H": 3}, {"sites": [4], "H": 5}]
    monkeypatch.setattr(incoming, "Atoms", MagicMock())
    monkeypatch.setattr(incoming, "balanced", MagicMock())
    incoming.assemble(a, events, [np.zeros((9, 3))] * 3, np.zeros(9, int))
    assert [e["product_indices"] for e in events] == [[20, 10], [29, 2], [38, 3]]
    b.__delitem__.assert_called_once_with([3, 5, 13])
    incoming.balanced.assert_called_once_with(a, b, "TMA", 3, 3)
    with pytest.raises(ValueError, match="Reused"):
        incoming.assemble(a, [events[0]] * 2, [], None)


def test_comparison_keeps_same_start_and_two_independent_outputs(monkeypatch, tmp_path):
    cfg = step.parse(["compare", "x", "--out", str(tmp_path), "--model", "dummy"])
    src = MagicMock(info={})
    src.symbols = []
    src.copy.side_effect = lambda: SimpleNamespace(info=src.info.copy())
    monkeypatch.setattr(step, "snapshot", MagicMock())
    monkeypatch.setattr(step, "audit", MagicMock())
    monkeypatch.setattr(step, "inventory", lambda a: SimpleNamespace(oh={4: 5}))

    def prepare(a, *args):
        a.info["status"] = "RELAXED"

    prep = MagicMock(side_effect=prepare)
    monkeypatch.setattr(step, "relax_stage", prep)
    calls = []

    def fake(a, calc, run):
        assert a.info == {"status": "RELAXED"}
        a.info["visited"] = True
        calls.append((run.batch_size, run.seed))
        step.dump(run.out / "summary.json", {"DMA": 2})
        step.dump(run.out / "stop.json", {"TMA_cycle": 2})

    monkeypatch.setattr(step, "saturate", fake)
    step.compare(src, object(), cfg)
    prep.assert_called_once()
    assert calls == [(1, 7), (0, 7)]
    with (tmp_path / "comparison.csv").open() as stream:
        assert [r["method"] for r in csv.DictReader(stream)] == ["sequential", "batch"]


@pytest.mark.parametrize(
    ("limit", "selected"), [(1, [0]), (2, [0, 4]), (10, [0, 4, 6])]
)
def test_greedy_pack_visits_distant_candidates(monkeypatch, limit, selected):
    search = incoming.Search.__new__(incoming.Search)
    coords = np.zeros((8, 3))
    coords[::2, :2] = [[0, 0], [29, 0], [12, 0], [0, 13]]
    search.a = SimpleNamespace(
        positions=coords,
        numbers=np.array([8, 1] * 4),
        cell=np.diag([30.0, 30.0, 40.0]),
        pbc=[True, True, False],
    )
    search.tma = np.zeros((13, 3))
    search.dma = np.zeros((9, 3))
    search.tnums = np.array([13] + [6, 1, 1, 1] * 3)
    search.dnums = search.tnums[:9]
    search.oh = {0: 1, 2: 3, 4: 5, 6: 7}
    search.bound = 7.0
    search.rules = SimpleNamespace(scale=0.88, trials=1)
    search.local = lambda o, h: (
        np.array([o, h]),
        np.zeros((2, 3)),
        np.array([0.0, 0.0, 1.0]),
    )
    monkeypatch.setattr(incoming, "frames", lambda *args: [np.eye(3)])
    monkeypatch.setattr(incoming, "clear", lambda *args: True)
    monkeypatch.setattr(incoming, "assemble", MagicMock())
    _, out = search.attempt(MagicMock(), limit, 5.0)
    assert [row["sites"][0] for row in out["events"]] == selected
    assert out["ch4"] == len(selected)
    assert out["spacing_deferred"] == int(limit > 1)
