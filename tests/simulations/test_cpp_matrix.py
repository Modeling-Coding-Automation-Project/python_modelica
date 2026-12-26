"""Exercise the fixed-size matrix bridge through the generated module's ABI."""

import shutil

import numpy as np
import pytest

from src.python_modelica.simulations.cpp_build import build_module


@pytest.fixture(scope="module")
def matrices(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    source = """
#include "cpp_matrix.hpp"
#include "python_numpy.hpp"

using namespace PythonNumpy;
using Dense = pm::Dense<3, 3>;
using Vector = pm::Dense<3, 1>;
using Sparse = SparseMatrix_Type<double, SparseAvailable<
    ColumnAvailable<false, true, true>,
    ColumnAvailable<true, false, false>,
    ColumnAvailable<true, false, true>>>;

template <class A, class B>
auto left_divide(const pm::Array &a, const pm::Array &b) {
    return pm::to_numpy(pm::solve(pm::from_numpy<A>(a), pm::from_numpy<B>(b)), b.ndim() == 1);
}

PYBIND11_MODULE(PM_MODULE_NAME, m) {
    m.def("sparse", [](const pm::Array &a) {
        return pm::to_numpy(pm::from_numpy<Sparse>(a));
    });
    m.def("multiply", [](const pm::Array &a, const pm::Array &b) {
        return pm::to_numpy(pm::from_numpy<Sparse>(a) * pm::from_numpy<Vector>(b), true);
    });
    m.def("solve", &left_divide<Dense, Vector>);
    m.def("solve_sparse", &left_divide<Sparse, Vector>);
    m.def("solve_matrix", &left_divide<Sparse, pm::Dense<3, 2>>);
    m.def("solve_diag", &left_divide<DiagMatrix_Type<double, 3>, Sparse>);
    m.def("cached", &pm::make_solver<Dense, 2>);
    m.def("cached_sparse", &pm::make_solver<Sparse, 2>);
    m.def("alternating", [](const pm::Array &a, const pm::Array &b) {
        pm::CachedLU<Dense, 2> cache;
        const auto *first = &cache.lookup(a);
        const auto *second = &cache.lookup(b);
        return first != second && first == &cache.lookup(a) && second == &cache.lookup(b);
    });
}
"""
    return build_module(tmp_path_factory.mktemp("matrices"), {"main.cpp": source})


def test_sparse_transfer_and_vector_product(matrices):
    # A strided integer input also checks casting and row/column order.
    a = np.arange(18).reshape(3, 6)[:, ::2]
    expected = np.array([[0., 2., 4.], [6., 0., 0.], [12., 0., 16.]])
    np.testing.assert_array_equal(matrices.sparse(a), expected)
    b = np.array([1., 2., -1.])
    np.testing.assert_array_equal(matrices.multiply(a, b), expected @ b)


@pytest.mark.parametrize("shape", [(), (3,), (2, 3), (3, 2), (3, 3, 1)])
def test_wrong_shape_rejected_before_copy(matrices, shape):
    with pytest.raises(ValueError, match="shape"):
        matrices.sparse(np.ones(shape))


@pytest.mark.parametrize("name", ["solve", "solve_sparse"])
def test_lu_pivoting_and_singular_matrix(matrices, name):
    solve = getattr(matrices, name)
    a = np.array([[0., 2., 3.], [4., 0., 0.], [1., 0., 2.]]) * 1e-15
    b = np.array([4., 5., 6.]) * 1e-15
    expected = np.linalg.solve(a, b)
    np.testing.assert_allclose(solve(a, b), expected)
    np.testing.assert_allclose(solve(a, b[:, None]), expected[:, None])
    a[2, 2] = 0.
    with pytest.raises(np.linalg.LinAlgError, match="Singular matrix"):
        solve(a, b)


def test_lu_multiple_right_hand_sides(matrices):
    a = np.array([[0., 2., 3.], [4., 0., 0.], [1., 0., 2.]])
    b = np.arange(6.).reshape(2, 3).T
    np.testing.assert_allclose(matrices.solve_matrix(a, b), np.linalg.solve(a, b), atol=1e-14)
    diagonal = np.diag([1e-16, -2., 3.])
    np.testing.assert_allclose(matrices.solve_diag(diagonal, a), np.linalg.solve(diagonal, a))


def test_alternating_matrices_keep_both_factorizations(matrices):
    a = np.eye(3)
    b = a.copy()
    b[1, 1] = np.nextafter(1., 2.)
    assert matrices.alternating(a, b)


@pytest.mark.parametrize("suffix", ["", "_sparse"])
def test_cached_lu_recomputes_rhs_and_detects_mutated_input(matrices, suffix):
    cached = getattr(matrices, "cached" + suffix)()
    reference = getattr(matrices, "solve" + suffix)
    a = np.array([[0., 2., 3.], [4., 0., 0.], [1., 0., 2.]]) * 1e-15
    b = np.array([4., 5., 6.]) * 1e-15
    for value in (2., 4., 2., 1., 3., 4.):
        a[2, 2] = value * 1e-15
        for rhs in (b, b[::-1]):
            np.testing.assert_array_equal(cached(a, rhs), reference(a, rhs))
    a[2, 2] = 0.
    for _ in range(2):
        with pytest.raises(np.linalg.LinAlgError, match="Singular matrix"):
            cached(a, b)
    a[2, 2] = 2e-15
    np.testing.assert_array_equal(cached(a, b), reference(a, b))
    with pytest.raises(ValueError, match="shape"):
        cached(a[:2], b)
