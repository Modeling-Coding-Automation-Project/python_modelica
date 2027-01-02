#pragma once

#include <pybind11/numpy.h>
#include "python_numpy_linalg_lu.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstring>
#include <list>
#include <memory>
#include <iterator>
#include <limits>
#include <tuple>
#include <utility>

namespace pm {

using Array = pybind11::array_t<double, pybind11::array::c_style | pybind11::array::forcecast>;

template <std::size_t Rows, std::size_t Cols>
using Dense = PythonNumpy::Matrix<PythonNumpy::DefDense, double, Rows, Cols>;

namespace detail {

// Expand only stored columns of sparse matrices. This keeps the number of
// set/get instantiations proportional to the number of nonzero slots.
template <class Pattern, std::size_t Start, std::size_t... I>
auto sparse_columns(std::index_sequence<I...>) {
    using Indices = PythonNumpy::CSRIndicesFromSparseAvailable<Pattern>;
    return std::index_sequence<Indices::list[Start + I]...>{};
}

template <class Matrix, std::size_t Row>
auto columns() {
    if constexpr (PythonNumpy::Is_Sparse_Matrix<Matrix>::value) {
        using Pattern = typename Matrix::SparseAvailable_Type;
        using Pointers = PythonNumpy::CSRPointersFromSparseAvailable<Pattern>;
        constexpr auto start = Pointers::list[Row];
        constexpr auto count = Pointers::list[Row + 1] - start;
        return sparse_columns<Pattern, start>(std::make_index_sequence<count>{});
    } else if constexpr (PythonNumpy::Is_Diag_Matrix<Matrix>::value) {
        return std::index_sequence<Row>{};
    } else {
        return std::make_index_sequence<Matrix::COLS>{};
    }
}

template <std::size_t Row, class Matrix, std::size_t... Col>
void load_row(Matrix &matrix, const double *row, std::index_sequence<Col...>) {
    (matrix.template set<Row, Col>(row[Col]), ...);
}

template <std::size_t Row, class Matrix, std::size_t... Col>
void store_row(const Matrix &matrix, double *row, std::index_sequence<Col...>) {
    ((row[Col] = matrix.template get<Row, Col>()), ...);
}

template <class Matrix, std::size_t... Row>
void load(Matrix &matrix, const double *data, std::index_sequence<Row...>, std::size_t stride = Matrix::COLS) {
    (load_row<Row>(matrix, data + Row * stride, columns<Matrix, Row>()), ...);
}

template <class Matrix, std::size_t... Row>
void store(const Matrix &matrix, double *data, std::index_sequence<Row...>, std::size_t stride = Matrix::COLS) {
    if constexpr (!PythonNumpy::Is_Dense_Matrix<Matrix>::value) {
        for (std::size_t i = 0; i < Matrix::ROWS; ++i)
            std::fill_n(data + i * stride, Matrix::COLS, 0.0);
    }
    (store_row<Row>(matrix, data + Row * stride, columns<Matrix, Row>()), ...);
}

template <class Solver>
Array solve_rhs(const Solver &solver, const Array &b, std::size_t n) {
    if ((b.ndim() != 1 && b.ndim() != 2) || std::size_t(b.shape(0)) != n)
        throw pybind11::value_error("Unexpected RHS shape");
    const std::size_t cols = b.ndim() == 1 ? 1 : b.shape(1);
    // A single column has historically returned a flat vector.
    Array result = cols == 1 ? Array(n) : Array({n, cols});
    if (cols) solver.solve_columns(b.data(), result.mutable_data(), cols);
    return result;
}

template <class A>
constexpr PythonNumpy::SparseLUMode lu_mode() {
    using Mode = PythonNumpy::SparseLUMode;
#if defined(PM_FIXED_STEP) && !defined(BASE_MATRIX_USE_FOR_LOOP_OPERATION_)
    constexpr auto n = A::ROWS;
    if constexpr (PythonNumpy::Is_Sparse_Matrix<A>::value && n > 16) {
        using Mask = typename A::SparseAvailable_Type;
        using Pointers = PythonNumpy::CSRPointersFromSparseAvailable<Mask>;
        if constexpr (n <= std::numeric_limits<std::size_t>::digits) {
            // Repeated stages amortize extra fixed-coordinate work. Include
            // fill from all possible pivots in the library's cost estimate.
            namespace lu = Base::Matrix::SparseLUDetail;
            using Layout = lu::Pattern<n, PythonNumpy::CSRIndicesFromSparseAvailable<Mask>, Pointers, true>;
            constexpr auto budget = 3 * Base::Matrix::IndexRange::MAX_FIXED_TRAVERSAL_WORK;
            if constexpr (lu::Work<Layout, n, n>::value <= budget) return Mode::Pruned;
        }
        // With many potential nonzeros the contiguous loop is cheaper than
        // the Shared kernel's per-row checks for zero multipliers.
        if constexpr (n > 32 && 3 * Pointers::list[n] >= n * n) return Mode::Loop;
    }
#endif
    return Mode::Automatic;
}

template <class A>
using LU = PythonNumpy::LinalgSolverLU<A, lu_mode<A>()>;

} // namespace detail

template <class Matrix>
void check_shape(const Array &array) {
    const bool vector = array.ndim() == 1 && Matrix::COLS == 1;
    const bool matrix_shape = array.ndim() == 2 && array.shape(1) == Matrix::COLS;
    if ((!vector && !matrix_shape) || array.shape(0) != Matrix::ROWS) {
        throw pybind11::value_error("Unexpected matrix shape");
    }
}

template <class Matrix>
Matrix from_numpy(const Array &array) {
    check_shape<Matrix>(array);
    Matrix matrix;
    detail::load(matrix, array.data(), std::make_index_sequence<Matrix::ROWS>{});
    return matrix;
}

template <class Matrix>
Array to_numpy(const Matrix &matrix, bool vector = false) {
    if (vector && Matrix::COLS != 1) {
        throw pybind11::value_error("Expected a column vector");
    }
    Array result = vector ? Array(Matrix::ROWS) : Array({Matrix::ROWS, Matrix::COLS});
    detail::store(matrix, result.mutable_data(), std::make_index_sequence<Matrix::ROWS>{});
    return result;
}

inline void check_lu(bool valid) {
    if (!valid) {
        pybind11::gil_scoped_acquire gil;
        auto linalg = pybind11::module_::import("numpy.linalg");
        PyErr_SetString(linalg.attr("LinAlgError").ptr(), "Singular matrix");
        throw pybind11::error_already_set();
    }
}

// Solve A X = B. The LU solver pivots once and reuses its factors for all RHS.
template <class A, class B>
auto solve(const A &a, const B &b) {
    static_assert(A::ROWS == A::COLS && A::ROWS == B::ROWS, "Incompatible LU dimensions");
    if constexpr (!PythonNumpy::Is_Dense_Matrix<B>::value) {
        return solve(a, b.create_dense());
    } else if constexpr (PythonNumpy::Is_Diag_Matrix<A>::value) {
        // The library's diagonal overload resets the pivot threshold.
        return solve(a.create_dense(), b);
    } else {
        detail::LU<A> lu;
        // A fixed absolute cutoff would reject nonsingular small-scale systems.
        lu.set_division_min(std::numeric_limits<double>::denorm_min());
        auto x = lu.template solve_refined<1, long double>(a, b);
        check_lu(lu.is_valid());
        return x;
    }
}

// Keep the original matrix for residual correction, together with its
// pivoted dense or sparse factors. The number of active contacts varies,
// so only the coefficient matrix dimensions are known at compile time.
template <class A>
class Factorized {
    static_assert(A::ROWS == A::COLS);
    using B = Dense<A::ROWS, 1>;
    A coefficients_;
    typename detail::LU<A>::Decomposition_Type lu_;

public:
    void factor(const double *values, std::size_t stride = A::COLS) {
        detail::load(coefficients_, values, std::make_index_sequence<A::ROWS>{}, stride);
        lu_.division_min = std::numeric_limits<double>::denorm_min();
        lu_.solve(coefficients_.matrix);
        check_lu(lu_.is_valid());
    }

    B solve_vector(const B &b) const {
        const auto rhs = b.matrix.get_row(0);
        // solve_refined would factor again. Repeat its correction on every RHS.
        B result;
        result.matrix.set_row(0, lu_.template refine<1, long double>(
            coefficients_.matrix, rhs, lu_.solve_rhs(rhs)));
        return result;
    }

    void solve_columns(const double *in, double *out, std::size_t cols) const {
        constexpr auto rows = std::make_index_sequence<A::ROWS>{};
        B rhs;
        for (std::size_t j = 0; j < cols; ++j) {
            detail::load(rhs, in + j, rows, cols);
            detail::store(solve_vector(rhs), out + j, rows, cols);
        }
    }

    Array solve(const Array &b) const {
        return detail::solve_rhs(*this, b, A::ROWS);
    }
};

// A single cache entry still covers the complete coefficient matrix. Only
// structurally independent diagonal blocks can be factored separately.
template <class... Blocks>
struct BlockDiagonal {
    static constexpr std::size_t ROWS = (Blocks::ROWS + ...);
    static constexpr std::size_t COLS = ROWS;
};

template <class... Blocks>
class Factorized<BlockDiagonal<Blocks...>> {
    static constexpr auto n = BlockDiagonal<Blocks...>::ROWS;
    std::tuple<Factorized<Blocks>...> factors;

public:
    void factor(const double *values) {
        std::size_t offset = 0;
        std::apply([&](auto&... block) {
            ((block.factor(values + offset * (n + 1), n), offset += Blocks::ROWS), ...);
        }, factors);
    }

    void solve_columns(const double *in, double *out, std::size_t cols) const {
        std::size_t offset = 0;
        std::apply([&](const auto&... block) {
            ((block.solve_columns(in + offset, out + offset, cols), offset += Blocks::ROWS * cols), ...);
        }, factors);
    }

    Array solve(const Array &b) const {
        return detail::solve_rhs(*this, b, n);
    }
};

// Symbolically generated networks can detect a change before assembling A.
// The same immutable factor is callable from Python and from a native RK4 stage.
template <class A>
void bind_network(pybind11::module_ &m) {
    pybind11::class_<Factorized<A>>(m, "network", pybind11::module_local())
        .def(pybind11::init([](const Array &a) {
            check_shape<A>(a);
            auto solver = std::make_unique<Factorized<A>>();
            solver->factor(a.data());
            return solver;
        }))
        .def("__call__", &Factorized<A>::solve);
}

// Device iterations and multibody solves already supply a numerical matrix.
// Never retain a reference to its mutable NumPy buffer. Compare every byte,
// including entries that changed from zero or by a single rounding bit.
template <class A, std::size_t Capacity>
class CachedLU {
    static_assert(Capacity > 0);
    static constexpr auto bytes = A::ROWS * A::COLS * sizeof(double);
    struct Entry {
        std::array<double, A::ROWS * A::COLS> snapshot;
        Factorized<A> solver;
    };
    std::list<Entry> entries_;

public:
    const Factorized<A> &lookup(const Array &a) {
        check_shape<A>(a);
        for (auto it = entries_.begin(); it != entries_.end(); ++it) {
            if (std::memcmp(it->snapshot.data(), a.data(), bytes) == 0) {
                entries_.splice(entries_.begin(), entries_, it);
                return entries_.front().solver;
            }
        }
        if (entries_.size() == Capacity) {
            entries_.splice(entries_.begin(), entries_, std::prev(entries_.end()));
        } else {
            entries_.emplace_front();
        }
        auto &entry = entries_.front();
        std::memcpy(entry.snapshot.data(), a.data(), bytes);
        try {
            entry.solver.factor(entry.snapshot.data());
        } catch (...) {
            entries_.pop_front();  // Never reuse a failed factorization.
            throw;
        }
        return entry.solver;
    }
};

template <class A, std::size_t Capacity>
pybind11::cpp_function make_solver() {
    // Keep lookup and solve in one call with the GIL held.
    return pybind11::cpp_function([cache = std::make_unique<CachedLU<A, Capacity>>()]
                                  (const Array &a, const Array &b) {
        return cache->lookup(a).solve(b);
    });
}

// The stage driver only needs this small interface. Keep the existing sparse
// layout, pivoting and residual correction behind it, even for multiple RHS.
struct MotionSolver {
    virtual ~MotionSolver() = default;
    virtual std::size_t size() const = 0;
    virtual void factor(const double *matrix) = 0;
    virtual void solve_columns(const double *in, double *out, std::size_t cols) = 0;
};

template <class A>
std::shared_ptr<MotionSolver> make_motion_solver() {
    struct Solver final : MotionSolver {
        std::array<double, A::ROWS * A::COLS> previous;
        Factorized<A> lu;
        bool valid = false;
        std::size_t size() const override { return A::ROWS; }
        void factor(const double *matrix) override {
            constexpr auto bytes = sizeof(double) * A::ROWS * A::COLS;
            if (valid && std::memcmp(previous.data(), matrix, bytes) == 0) return;
            valid = false;
            std::memcpy(previous.data(), matrix, bytes);
            lu.factor(matrix);
            valid = true;
        }
        void solve_columns(const double *in, double *out, std::size_t cols) override {
            lu.solve_columns(in, out, cols);
        }
    };
    return std::make_shared<Solver>();
}

} // namespace pm
