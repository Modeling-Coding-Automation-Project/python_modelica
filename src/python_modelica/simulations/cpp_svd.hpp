#pragma once

#include "cpp_matrix.hpp"
#include "python_numpy_singular_value_decomposition.hpp"

#include <cmath>
#include <functional>
#include <type_traits>
#include <vector>

namespace pm::svd {

namespace py = pybind11;
using Indices = std::vector<std::size_t>;

// The dimensions and the CSR slots belong to the mechanism, not its initial
// pose. Bind the nonzero slots once and keep the workspaces per simulator.
struct Block {
    Indices rows;
    std::vector<double> sigma;
    virtual ~Block() = default;
    virtual bool factor() = 0;
    virtual void scatter(std::size_t column, double *out) const = 0;
};

template<class Matrix, bool Vectors>
struct Component final : Block {
    Matrix input;
    PythonNumpy::LinalgSolverSVD<Matrix, Vectors> solver;
    using Solver = decltype(solver);
    std::conditional_t<Vectors, typename Solver::U_Type, bool> left;

    bool factor() override {
        solver.solve(input);
        if (!solver.is_valid()) return false;
        std::array<double, Solver::K> values;
        solver.get_singular_values(values);
        for (double s : values)
            if (!std::isfinite(s) || s < 0.) return false;
        sigma.assign(values.begin(), values.end());
        if constexpr (Vectors) solver.get_U(left);
        return true;
    }

    void scatter(std::size_t column, double *out) const override {
        if constexpr (Vectors) {
            for (std::size_t i = 0; i < rows.size(); ++i)
                out[rows[i]] = left.unsafe_access(i, column);
        }
    }
};

class Basis {
    std::size_t m, n, rank;
    bool jacobian;
    std::vector<std::unique_ptr<Block>> blocks;
    std::vector<std::pair<std::size_t, double *>> slots;
    Indices omitted;
    std::vector<double> spectrum, reference;
    double radius_squared = 0.;

public:
    std::size_t calls = 0, reused = 0, fallbacks = 0;

    Basis(std::size_t m, std::size_t n, std::size_t rank, bool jacobian)
        : m(m), n(n), rank(rank), jacobian(jacobian) {}
    Basis(const Basis &) = delete;

    template<class Matrix, bool Vectors>
    void add(Indices rows, const Indices &cols) {
        auto block = std::make_unique<Component<Matrix, Vectors>>();
        auto &a = block->input;
        if (rows.size() != Matrix::ROWS || cols.size() != Matrix::COLS ||
            *std::max_element(rows.begin(), rows.end()) >= m ||
            *std::max_element(cols.begin(), cols.end()) >= n || Vectors != (rank < m))
            throw py::value_error("Invalid SVD block layout");
        for (std::size_t i = 0; i < rows.size(); ++i) {
            auto bind = [&](std::size_t j, double &value) {
                slots.emplace_back(rows[i] * n + cols[j], &value);
            };
            if constexpr (PythonNumpy::Is_Sparse_Matrix<Matrix>::value) {
                using Pattern = typename Matrix::SparseAvailable_Type;
                using Offset = PythonNumpy::CSRPointersFromSparseAvailable<Pattern>;
                using Column = PythonNumpy::CSRIndicesFromSparseAvailable<Pattern>;
                for (std::size_t k = Offset::list[i]; k < Offset::list[i+1]; ++k)
                    bind(Column::list[k], a.unsafe_access(k));
            } else if constexpr (PythonNumpy::Is_Diag_Matrix<Matrix>::value) {
                bind(i, a.unsafe_access(i));
            } else {
                for (std::size_t j = 0; j < cols.size(); ++j)
                    bind(j, a.unsafe_access(i, j));
            }
        }
        block->rows = std::move(rows);
        blocks.push_back(std::move(block));
    }

    void prepare() {
        std::vector<bool> used(m*n);
        for (const auto &slot : slots) used[slot.first] = true;
        for (std::size_t i = 0; i < used.size(); ++i)
            if (!used[i]) omitted.push_back(i);
    }

    // None requests the reference decomposition. True means every original
    // row is independent, so the identity is an exact orthonormal basis.
    py::object operator()(const Array &a, bool assembled, bool reuse) {
        if (a.ndim() != 2 || std::size_t(a.shape(0)) != m || std::size_t(a.shape(1)) != n)
            throw py::value_error("Unexpected SVD matrix shape");
        const auto *data = a.data();
        if (reuse && radius_squared > 0.) {
            // Singular values move by at most ||A-A0||_F. Compare against
            // the last factored matrix, never against the previous step.
            double change = 0.;
            for (std::size_t i = 0; i < reference.size(); ++i) {
                const double delta = data[i] - reference[i];
                change += delta * delta;
            }
            if (change < radius_squared) {
                ++reused;
                return py::bool_(true);
            }
        }
        double noise = 0.;
        for (auto i : omitted) noise += data[i] * data[i];
        if (!std::isfinite(noise)) return py::none();
        for (auto [index, slot] : slots) *slot = data[index];
        spectrum.clear();
        for (auto &block : blocks) {
            if (!block->factor()) return py::none();
            spectrum.insert(spectrum.end(), block->sigma.begin(), block->sigma.end());
        }
        if (spectrum.empty()) return py::none();
        const double scale = std::max(1., *std::max_element(spectrum.begin(), spectrum.end()));
        const double cutoff = jacobian ? 1.e-10 * scale : 1.e-10;
        const double omitted_norm = std::sqrt(noise);
        const double guard = omitted_norm + 32 * std::numeric_limits<double>::epsilon()
                                               * std::max(m, n) * scale;
        // Do not silently discard an unexpected coefficient, e.g. if the
        // partition of compressed rows changed. Resolve close calls in LAPACK.
        if (guard >= cutoff || omitted_norm > 0.01 * cutoff) return py::none();
        std::size_t count = 0;
        for (double s : spectrum) {
            if (std::abs(s - cutoff) <= guard) return py::none();
            count += s > cutoff;
        }
        if (rank == m) {
            if (count != m) return py::none();
            if (reuse) {
                // Half the available margin also covers the change in the
                // relative cutoff, rounding and the omitted input roundoff.
                const double radius = (*std::min_element(spectrum.begin(), spectrum.end())
                                       - cutoff - guard) * .5;
                reference.assign(data, data + m*n);
                radius_squared = radius * radius;
            }
            return py::bool_(true);
        }
        double keep = cutoff;
        if (jacobian && count != rank) {
            if (assembled || count < rank || rank == 0) return py::none();
            // Intermediate stages may have additional small singular values.
            // Select the global top r before restoring the block ordering.
            std::sort(spectrum.begin(), spectrum.end(), std::greater<double>());
            if (spectrum[rank-1] - spectrum[rank] <= 2 * guard) return py::none();
            keep = spectrum[rank];
            count = rank;
        }
        Array basis({count, m});
        auto *out = basis.mutable_data();
        std::fill_n(out, count * m, 0.);
        for (auto &block : blocks) {
            for (std::size_t i = 0; i < block->sigma.size(); ++i) {
                if (block->sigma[i] <= keep) continue;
                block->scatter(i, out);
                out += m;
            }
        }
        return basis;
    }
};

inline void bind(py::module_ &m) {
    py::class_<Basis>(m, "ConstraintSVD", py::module_local())
        .def_readonly("calls", &Basis::calls)
        .def_readonly("reused", &Basis::reused)
        .def_readonly("fallbacks", &Basis::fallbacks)
        .def("__call__", [](Basis &basis, const Array &a, bool assembled, bool reuse) {
            auto result = basis(a, assembled, reuse);
            ++basis.calls;
            if (result.is_none()) ++basis.fallbacks;
            return result;
        }, py::arg("matrix"), py::arg("assembled") = false, py::arg("reuse") = true);
}

} // namespace pm::svd
