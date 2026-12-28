"""Fast tests of controls and math. No structures, potentials or dynamics."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from ald_mlip import step
from ald_mlip.film import components
from ald_mlip.local import force_error, masks


def args(stage, *extra):
    return step.parse(
        [stage, "source.xyz", "--model", "unused", "--out", "new", *extra]
    )


def test_modes_preserve_active_atoms_and_bottom():
    d = np.array([0.0, 3.0, 5.0, 5.1, 12.0, 12.1])
    active, crop = masks(d, {1}, 5, 7, True)
    other, full = masks(d, {1}, 5, 7, False)
    assert list(active) == [True, False, True, False, False, False]
    np.testing.assert_array_equal(active, other)
    assert full.all() and crop.sum() == 5


def test_vector_force_error():
    a = np.array([[3.0, 4.0, 0.0], [0.0, 0.0, 0.0]])
    stats = force_error(a, np.zeros_like(a))
    assert stats["max_delta_eV_A"] == 5
    assert stats["rms_delta_eV_A"] == pytest.approx(np.sqrt(12.5))


def test_periodic_seam_is_not_itself_percolation():
    links = [(1, 2, [1, 0]), (2, 3, [0, 0])]
    assert components([1, 2, 3], links) == [{"size": 3, "wrap_xy": [False, False]}]
    links.append((3, 1, [0, 0]))
    assert components([1, 2, 3, 4], links) == [
        {"size": 3, "wrap_xy": [True, False]},
        {"size": 1, "wrap_xy": [False, False]},
    ]


def test_schedule_and_defaults():
    cfg = args("anneal")
    assert cfg.ramp_ps * 1000 / cfg.dt_fs == cfg.hold_ps * 1000 / cfg.dt_fs == 4000
    assert args("first", "--region", "full").region == "full"
    assert args("first").region == "crop"


@pytest.mark.parametrize(
    "argv",
    [
        ["anneal", "--geometry-only"],
        ["water", "--model", "m", "--fmax", "nan"],
        ["first", "--model", "m", "--radius", "2"],
        ["saturate", "--model", "m", "--patience", "0"],
    ],
)
def test_errors(argv):
    with pytest.raises(SystemExit):
        step.parse([argv[0], "x.xyz", "--out", "new", *argv[1:]])


def test_resume_stops_only_after_complete_empty_passes(monkeypatch, tmp_path):
    cfg = args("saturate", "--max-events", "256")
    cfg.out = tmp_path
    obj = MagicMock(info={"ald_stage": "first", "ald_cycle": 1})
    monkeypatch.setattr(step, "summary", lambda a: {"C": 2, "CH3": 2})
    calls = []

    def empty(*a, **kw):
        calls.append(kw)
        return obj, {"events": []}

    monkeypatch.setattr(step, "exchange", empty)
    monkeypatch.setattr(step, "inventory", lambda a: "inventory")
    factory = MagicMock(return_value=SimpleNamespace(attempt=empty))
    monkeypatch.setattr(step, "Search", factory)
    for name in ["record", "save", "balanced"]:
        monkeypatch.setattr(step, name, MagicMock())
    step.saturate(obj, None, cfg)
    assert calls == [{"limit": 1, "inv": "inventory"}, {}, {}, {}]
    factory.assert_called_once()
    step.save.assert_called_once_with(obj, cfg, "saturated")
    cfg.max_events = 1
    step.save.reset_mock()
    with pytest.raises(RuntimeError, match="limit"):
        step.saturate(obj, None, cfg)
    step.save.assert_not_called()


def test_md_sequence_without_model_or_atoms(monkeypatch, tmp_path):
    cfg = args("anneal")
    cfg.out = tmp_path
    order = []
    for name in ("record", "dump", "network", "snapshot", "audit"):
        monkeypatch.setattr(step, name, MagicMock())

    def fake_md(*a, **kw):
        assert a[3:8] == (300.0, 600.0, 0.25, 4000, 4000)
        order.append("md")
        return {}

    monkeypatch.setattr(step, "ramp", fake_md)
    monkeypatch.setattr(step, "relax_stage", lambda *a: order.append("relax"))
    monkeypatch.setattr(step, "save", lambda *a: order.append(a[-1]))
    step.anneal(SimpleNamespace(info={}), None, cfg)
    assert order == ["md", "relax", "anneal"]
