"""Pure array and mocked control-flow tests, no slab generation or dynamics."""

from itertools import product
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from ald_mlip import incoming
from ald_mlip.spatial import PeriodicIndex


@pytest.mark.parametrize("skew", [0.0, 4.2, -6.5])
def test_index_matches_exhaustive_images(skew):
    xy = np.array([[10.0, 0.0], [skew, 9.0]])
    rng = np.random.default_rng(11)
    f = rng.uniform(-1, 2, (52, 2))
    xyz = np.column_stack((f @ xy, rng.uniform(-5.0, 5.0, len(f))))
    pad = 7.5
    tree = PeriodicIndex(xyz, xy, pad)
    for i in range(8):
        idx, vec = tree.near(i)
        brute = []
        for shift in product(range(-4, 5), repeat=2):
            d = xyz - xyz[i]
            d[:, :2] += shift @ xy
            brute.extend(
                (int(j), *row.round(9))
                for j, row in enumerate(d)
                if row @ row <= pad**2
            )
        assert sorted((int(j), *row.round(9)) for j, row in zip(idx, vec)) == sorted(
            brute
        )


def test_near_restricts_ids_and_does_not_wrap_z():
    xyz = np.array(
        [[0.0, 0.0, 0.0], [29.5, 0.0, 0.0], [0.0, 0.0, 29.5], [0.3, 0.0, 0.0]]
    )
    tree = PeriodicIndex(xyz, 30 * np.eye(3), 1.0, [1, 2])
    idx, d = tree.near(0)
    assert list(idx) == [1]
    np.testing.assert_allclose(d, [[-0.5, 0.0, 0.0]])


def test_local_frames_ignore_lab_z_and_are_reproducible():
    seed = 9
    for direction in np.eye(3):
        trial = np.array(
            list(incoming.frames(direction, np.random.default_rng(seed), 24))
        )
        np.testing.assert_allclose(np.linalg.det(trial), 1.0)
        assert trial[0, :, 2] @ direction > 0.9
        assert trial[-1, :, 2] @ direction < -0.9
        again = list(incoming.frames(direction, np.random.default_rng(seed), 24))
        np.testing.assert_allclose(trial, again)


def test_distant_overhead_point_is_not_a_veto():
    pose = np.array([[2.0, 0.0, 0.0]])
    assert incoming.clear(pose, np.array([[2.0, 0.0, 8.0]]), np.array([[4.0]]))
    assert not incoming.clear(pose, np.array([[2.0, 0.0, 1.0]]), np.array([[4.0]]))


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ([False, False, False], (3, 0, 1, 0)),
        ([True, False, False, False], (3, 1, 0, 1)),
        ([False, True, True], (2, 1, 0, 0)),
    ],
)
def test_joint_gate_stops_at_first_success(monkeypatch, answers, expected):
    # Synthetic arrays and mocked decisions isolate the two-stage gate.
    search = incoming.Search.__new__(incoming.Search)
    search.a = MagicMock(numbers=np.array([8, 1]), positions=np.zeros((2, 3)))
    search.rules = SimpleNamespace(scale=0.88, trials=3)
    search.oh = {0: 1}
    search.bound = 7.0
    search.tma = np.zeros((13, 3))
    search.dma = np.zeros((9, 3))
    search.tnums = np.array([13] + [6, 1, 1, 1] * 3)
    search.dnums = search.tnums[:9]
    search.local = MagicMock(
        return_value=(np.arange(2), np.zeros((2, 3)), np.array([1.0, 0.0, 0.0]))
    )
    check = MagicMock(side_effect=answers)
    monkeypatch.setattr(incoming, "clear", check)
    monkeypatch.setattr(incoming, "Atoms", MagicMock())
    monkeypatch.setattr(incoming, "balanced", MagicMock())
    _, r = search.attempt(np.random.default_rng(7))
    search.local.assert_called_once()
    assert (
        tuple(r[k] for k in ("tma_trials", "dma_trials", "tma_blocked", "dma_blocked"))
        == expected
    )
    for call in check.call_args_list:
        pose, env, limits = call.args
        assert limits.shape == (len(pose), len(env))
        assert len(env) == (2 if len(pose) == 13 else 1)
    assert len(r["events"]) == int(sum(expected[2:]) == 0)
    assert search.a.copy.call_count == len(r["events"])
