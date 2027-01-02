"""SVD sparsity is determined by paths, not by one numerical pose."""

from types import SimpleNamespace

import numpy as np
import pytest

from src.python_modelica.app import _load_example
from src.python_modelica.blocks.multibody import INTERFACES, interface_joint
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.multibody import MultibodySystem
from src.python_modelica.simulations.svd_structure import blocks, constraint_mask, initial_ranks, projection_mask


@pytest.mark.parametrize("name, nnz, shapes, ranks, projection", [
    ("hybrid_car", 288, [(12, 15), (15, 16), (15, 16)], (12, 15, 15),
     [(13, 15), (15, 16), (15, 16)] + [(1, 1)] * 5),
    ("excavator", 60, [(5, 3), (5, 3), (10, 5)], (2, 2, 4),
     [(3, 3), (3, 3), (5, 5)] + [(1, 1)] * 11),
    ("centrifugal_governor", 30, [(10, 5)], (4,), [(5, 5), (1, 1)]),
    ("four_bar", 15, [(5, 3)], (2,), []),
])
def test_loop_structures(name, nnz, shapes, ranks, projection):
    parts, _ = physical_parts(_load_example(name))
    spatial = [interface_joint(p) if p["type"] in INTERFACES else p for p in parts
               if p["domain"] == "multibody" or p["type"] in INTERFACES]
    system = MultibodySystem(spatial, 0., preview=True)
    mask = constraint_mask(system)
    split = blocks(mask)
    assert mask.sum() == nnz
    assert [part.shape for _, _, part in split] == shapes
    assert initial_ranks(system, split) == ranks
    if system.driven:
        g = projection_mask(system, split, ranks)
        assert [part.shape for _, _, part in blocks(g)] == projection
        np.testing.assert_array_equal(
            g[system.rank:], system.identity[system.driven])
        if system.rank == len(mask):
            np.testing.assert_array_equal(g[:system.rank], mask)
        else:
            start = 0
            for (_, cols, _), rank in zip(split, ranks, strict=True):
                assert g[start:start + rank, cols].all()
                start += rank

    def jacobian(y):
        return system._constraints(system.motions(y), y[system.state.split:])[1]

    trial = system.state.y.copy()
    system.state.displace(
        trial, np.random.default_rng(123).normal(size=system.n))
    jac = jacobian(trial)
    np.testing.assert_allclose(jac[~mask], 0., atol=1e-12)
    if name == "hybrid_car":
        initial = jacobian(system.state.y)
        assert np.any((np.abs(initial) < 1e-12) & (np.abs(jac) > 1e-4))


def test_interleaved_components_and_empty_rows_and_columns():
    mask = np.array([[0, 0, 1, 0], [1, 0, 0, 0], [0, 0, 0, 1],
                     [0, 0, 0, 0], [0, 0, 1, 1]], dtype=bool)
    split = blocks(mask)
    assert [(r, c) for r, c, _ in split] == [((0, 2, 4), (2, 3)), ((1,), (0,))]
    restored = np.zeros_like(mask)
    for rows, cols, local in split:
        restored[np.ix_(rows, cols)] = local
    np.testing.assert_array_equal(restored, mask)
    assert blocks(np.zeros_like(mask)) == []


def test_initial_rank_uses_the_assembled_projector():
    system = SimpleNamespace(
        rank=2, initial_row_weights=np.array([1., 0., 1.]))
    split = blocks(np.eye(3, dtype=bool))
    assert initial_ranks(system, split) == (1, 0, 1)
    system.initial_row_weights[:] = [.5, .5, 1.]
    assert initial_ranks(system, split) is None
    system.initial_row_weights[:] = [1., 0., 1.]
    system.rank = 1
    assert initial_ranks(system, split) is None
