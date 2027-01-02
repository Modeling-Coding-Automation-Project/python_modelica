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
    np.testing.assert_allclose(matrices.solve_matrix(
        a, b), np.linalg.solve(a, b), atol=1e-14)
    diagonal = np.diag([1e-16, -2., 3.])
    np.testing.assert_allclose(matrices.solve_diag(
        diagonal, a), np.linalg.solve(diagonal, a))


@pytest.mark.parametrize("suffix", ["", "_sparse"])
def test_cached_lu_variable_rhs_count(matrices, suffix):
    solve = getattr(matrices, "cached" + suffix)()
    a = np.array([[0., 2., 3.], [4., 0., 0.], [1., 0., 2.]])
    # Reuse one pivoted factor as the number of active contact points varies.
    for cols in (3, 9, 0, 1, 5):
        b = np.arange(cols * 3.).reshape(cols, 3).T
        if cols == 1:
            np.testing.assert_array_equal(solve(a, b), solve(a, b[:, 0]))
        else:
            x = solve(a, b)
            np.testing.assert_allclose(x, np.linalg.solve(a, b), atol=1e-14)
            for j in range(cols):
                np.testing.assert_array_equal(x[:, j], solve(a, b[:, j]))
    for shape in ((), (2, 3), (3, 2, 1)):
        with pytest.raises(ValueError, match="shape"):
            solve(a, np.ones(shape))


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


def test_fixed_step_lu_partition_uses_both_triangles_and_structural_zeros():
    from src.python_modelica.simulations.cpp import _lu_blocks

    mask = np.kron(np.eye(12, dtype=bool), np.ones((6, 6), dtype=bool))
    assert [len(block) for block in _lu_blocks(mask)] == [24, 24, 24]
    for i, j in [(0, 71), (71, 0)]:
        linked = mask.copy()
        # A possible link, even if its initial value is zero.
        linked[i, j] = True
        full, = _lu_blocks(linked)
        np.testing.assert_array_equal(full, linked)


def test_fixed_step_pruning_and_independent_solve_cache(tmp_path):
    from src.python_modelica.simulations.cpp import _Source

    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    mask = np.kron(np.eye(12, dtype=bool), np.ones((6, 6), dtype=bool))
    # Include unequal blocks and a remainder with its own pivot order.
    mask[-12:, -12:] = True
    mask = mask[:-3, :-3]

    def sources(adaptive):
        source = _Source()
        source.solve("separate", mask)
        narrow = np.eye(36, dtype=bool)
        narrow |= np.eye(36, k=1, dtype=bool)
        name = source.matrix(narrow)
        # Over the native word width, retain Shared (via Automatic) on
        # narrow bands and switch to Loop for more densely coupled systems.
        wide = np.tril(np.ones((65, 65), dtype=bool))
        dense_name = source.matrix(wide)
        band_name = source.matrix(
            np.eye(65, dtype=bool) | np.eye(65, k=1, dtype=bool))
        if not adaptive:
            source.functions.append(
                f"static_assert(sizeof(std::size_t) < 8 || pm::detail::lu_mode<{name}::type>() "
                "== PythonNumpy::SparseLUMode::Pruned);")
            for matrix, mode in [(dense_name, "Loop"), (band_name, "Automatic")]:
                source.functions.append(
                    f"static_assert(pm::detail::lu_mode<{matrix}::type>() "
                    f"== PythonNumpy::SparseLUMode::{mode});")
        return source.generate(adaptive=adaptive)

    adaptive = sources(True)["main.cpp"]
    assert "BlockDiagonal" not in adaptive and "PM_FIXED_STEP" not in adaptive
    fixed = sources(False)
    assert "BlockDiagonal" in fixed["main.cpp"]
    cached = build_module(tmp_path, fixed).separate()
    n = len(mask)
    rng = np.random.default_rng(42)
    a = rng.normal(size=mask.shape) * mask + np.eye(n) * 12
    a[[-1, -2]] = a[[-2, -1]]
    rhs = rng.normal(size=n)
    for b in (rhs, rhs[::-1], rng.normal(size=(n, 9)), rng.normal(size=(3, n)).T):
        np.testing.assert_allclose(
            cached(a, b), np.linalg.solve(a, b), rtol=1e-12, atol=1e-14)
    # A changed later block must invalidate the entire cached factorization.
    a[25, 25] += 1.
    np.testing.assert_allclose(
        cached(a, rhs), np.linalg.solve(a, rhs), atol=1e-14)
    singular = a.copy()
    singular[-1] = 0.
    for _ in range(2):
        with pytest.raises(np.linalg.LinAlgError, match="Singular matrix"):
            cached(singular, rhs)
    np.testing.assert_allclose(
        cached(a, rhs), np.linalg.solve(a, rhs), atol=1e-14)
    with pytest.raises(ValueError, match="shape"):
        cached(a, rhs[:-1])
