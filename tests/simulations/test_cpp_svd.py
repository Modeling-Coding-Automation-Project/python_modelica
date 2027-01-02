"""Check native projection decisions independently of signs and basis order."""

import shutil

import numpy as np
import pytest

from src.python_modelica.simulations import cpp, cpp_build, svd_structure
from src.python_modelica.simulations.multibody import MultibodySystem

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(
    not shutil.which("cmake"), reason="CMake is optional")


@pytest.fixture(scope="module")
def module(tmp_path_factory):
    source = cpp._Source()
    # Interleaved components, with a sparse wide component, an isolated
    # column and an empty row.
    mask = np.array([[1, 0, 1, 0, 0],
                     [0, 1, 0, 0, 0],
                     [0, 0, 1, 0, 1],
                     [0, 0, 0, 0, 0]], dtype=bool)
    for name, rank, jacobian in (("svd_j", 2, True), ("svd_g", 2, False)):
        source.svd(name, mask.shape, svd_structure.blocks(
            mask), rank, jacobian=jacobian)
    full = mask[:3]
    source.svd("full", full.shape, svd_structure.blocks(
        full), 3, jacobian=True)
    return cpp_build.build_module(tmp_path_factory.mktemp("svd"), source.generate())


def test_global_threshold_and_trial_rank(module):
    j, g = module.svd_j(), module.svd_g()
    a = np.diag([100., 1.1e-8, 9e-9, 0.])
    a = np.asfortranarray(np.column_stack([a, np.zeros(4)]))
    original = a.copy()
    b = j(a, assembled=True)
    np.testing.assert_allclose(b.T @ b, np.diag([1., 1., 0., 0.]))
    # For G the cutoff is absolute, and its compressed row count can change.
    c = g(a)
    np.testing.assert_allclose(c.T @ c, np.diag([1., 1., 1., 0.]))
    np.testing.assert_array_equal(a, original)
    # A trial pose may have extra directions. Keep the largest two across
    # all blocks even when both happen to come from the same component.
    a[2, 4] = 2.
    trial = j(a)
    np.testing.assert_allclose(
        trial.T @ trial, np.diag([1., 0., 1., 0.]), atol=1e-13)
    assert j(a, assembled=True) is None
    assert j.fallbacks == 1
    a[:] = 0.
    assert j(a) is None
    assert g(a).shape == (0, 4)


def test_rank_certificate_uses_original_snapshot_and_detects_singularity(module):
    solve = module.full()
    a = np.eye(3, 5)
    assert solve(a) is True
    a[2, 2] = .7
    assert solve(a) is True
    assert solve.reused == 1
    a[2, 2] = .4
    assert solve(a) is True
    assert solve.reused == 1
    assert solve(a, reuse=False) is True
    assert solve.reused == 1
    a[2, 2] = 0.
    assert solve(a) is None
    assert (solve.calls, solve.fallbacks) == (5, 1)
    assert module.full().calls == 0


def test_unexpected_sparsity_nonfinite_and_cutoff_take_reference_path(module):
    solve = module.svd_j()
    a = np.eye(4, 5)
    a[2:, :] = 0.
    a[3, 4] = .2
    assert solve(a) is None
    a[3, 4] = 1e-16
    assert solve(a, assembled=True) is not None
    a[1, 1] = 1e-10
    assert solve(a) is None
    a[1, 1] = np.nan
    assert solve(a) is None
    with pytest.raises(ValueError, match="shape"):
        solve(np.ones((5, 4)))


def test_native_basis_and_reference_fallback_share_singularity_checks(module):
    system = MultibodySystem.__new__(MultibodySystem)
    system._svd_j = module.svd_j()
    system.rank = 2
    system.loop_names = "loop"
    a = np.array([[1., 0., 2., 0., 0.],
                  [0., 0., 0., 0., 0.],
                  [0., 0., 1., 0., 3.],
                  [0., 0., 0., 0., 0.]])
    b = system._independent(a, assembled=True)
    np.testing.assert_allclose(b.T @ b @ a, a, atol=1e-13)
    assert system._svd_j.fallbacks == 0
    a[3, 3] = 10.
    # The extra entry lies outside the compiled pattern.
    b = system._independent(a)
    left = np.linalg.svd(a, full_matrices=False)[0][:, :2]
    np.testing.assert_allclose(b.T @ b, left @ left.T, atol=1e-13)
    with pytest.raises(ValueError, match="loop"):
        system._independent(a, assembled=True)
    with pytest.raises(ValueError, match="loop"):
        system._independent(np.zeros_like(a))
