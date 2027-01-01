#pragma once

#include "cpp_adaptive_common.hpp"
#include <complex>
#include <cstddef>
#include <functional>
#include <numeric>
#include <utility>

namespace pm::adaptive::radau_detail {

// One symbolic ordering for all shifts of the same Jacobian. The CSC pattern
// need not include its diagonal. The identity term is added during scatter.
struct SparsePlan {
    using Indices = std::vector<std::size_t>;
    Indices offsets, rows, order;

    // The same CSC indices are used by coloring, differences and LU.
    void analyze() {
        const auto n = offsets.size() - 1;
        // Reverse Cuthill–McKee on the undirected graph of J + J^T keeps
        // neighboring states together even if positions and speeds are split.
        std::vector<Indices> graph(n);
        for (std::size_t j = 0; j < n; ++j) {
            for (auto k = offsets[j]; k < offsets[j+1]; ++k) {
                const auto i = rows[k];
                if (i != j) {
                    graph[j].push_back(i);
                    graph[i].push_back(j);
                }
            }
        }
        for (auto& neighbors : graph) {
            std::sort(neighbors.begin(), neighbors.end());
            neighbors.erase(std::unique(neighbors.begin(), neighbors.end()), neighbors.end());
        }
        auto by_degree = [&](std::size_t i, std::size_t j) {
            const auto a = graph[i].size(), b = graph[j].size();
            return a != b ? a < b : i < j;
        };
        Indices roots(n);
        std::iota(roots.begin(), roots.end(), std::size_t{0});
        std::sort(roots.begin(), roots.end(), by_degree);
        std::vector<bool> seen(n);
        order.reserve(n);
        for (auto root : roots) {
            if (seen[root]) continue;
            auto next = order.size();
            order.push_back(root);
            seen[root] = true;
            while (next < order.size()) {
                const auto start = order.size();
                for (auto i : graph[order[next++]]) {
                    if (seen[i]) continue;
                    seen[i] = true;
                    order.push_back(i);
                }
                std::sort(order.begin() + start, order.end(), by_degree);
            }
        }
        std::reverse(order.begin(), order.end());
    }
};

// Left-looking sparse LU of shift*I - J with numerical row pivoting.
// Each column holds U entries, the pivot and L entries. Row indices stay
// in their original coordinates, so a new pivot never rewrites old factors.
template<class Scalar>
class SparseLU {
    struct Entry {
        std::size_t row;
        Scalar value;
    };
    struct Column {
        std::size_t upper, lower, end, pivot;
        Scalar diagonal;
    };

    const SparsePlan& plan;
    std::vector<Column> columns;
    std::vector<Entry> entries;
    std::vector<Scalar> work;
    SparsePlan::Indices rank, mark, active, candidates;
    std::vector<std::pair<std::size_t, std::size_t>> swaps;

    // A column can reach an earlier pivot through fill as well as through
    // an original entry. Process reached pivots in increasing elimination
    // order. Each L column only introduces rows later in that order.
    Scalar& slot(std::size_t k, std::size_t i) {
        if (mark[i] != k) {
            mark[i] = k;
            work[i] = Scalar{};
            if (rank[i] < k) {
                active.push_back(rank[i]);
                std::push_heap(active.begin(), active.end(), std::greater<>{});
            } else {
                candidates.push_back(i);
            }
        }
        return work[i];
    }

    static double weight(double x) { return std::abs(x); }
    static double weight(std::complex<double> x) {
        return std::abs(x.real()) + std::abs(x.imag());
    }

public:
    explicit SparseLU(const SparsePlan& pattern)
        : plan(pattern), columns(plan.order.size()), work(columns.size()),
          rank(columns.size()), mark(columns.size()) {
        entries.reserve(plan.rows.size());
    }

    bool factor(const Vector& jacobian, Scalar shift) {
        if (jacobian.size() != plan.rows.size())
            throw Failure("Invalid sparse Jacobian value count");
        const auto n = columns.size();
        std::fill(rank.begin(), rank.end(), n);
        std::fill(mark.begin(), mark.end(), n);
        entries.clear();
        active.clear();
        swaps.clear();
        for (std::size_t k = 0; k < n; ++k) {
            const auto j = plan.order[k];
            candidates.clear();
            slot(k, j) = shift;
            for (auto p = plan.offsets[j]; p < plan.offsets[j+1]; ++p) {
                if (jacobian[p] != 0.) slot(k, plan.rows[p]) -= jacobian[p];
            }

            auto& col = columns[k];
            col.upper = entries.size();
            while (!active.empty()) {
                std::pop_heap(active.begin(), active.end(), std::greater<>{});
                const auto& prior = columns[active.back()];
                active.pop_back();
                const auto u = work[prior.pivot];
                if (u == Scalar{}) continue;
                if (!std::isfinite(weight(u))) return false;
                entries.push_back({prior.pivot, u});
                for (auto p = prior.lower; p < prior.end; ++p) {
                    const auto& entry = entries[p];
                    slot(k, entry.row) -= entry.value * u;
                }
            }

            double largest = 0.;
            for (auto i : candidates) {
                const auto size = weight(work[i]);
                if (!std::isfinite(size)) return false;
                if (size > largest) {
                    col.pivot = i;
                    largest = size;
                }
            }
            if (!largest) return false;
            rank[col.pivot] = k;
            col.diagonal = work[col.pivot];
            col.lower = entries.size();
            for (auto i : candidates) {
                if (i != col.pivot && work[i] != Scalar{})
                    entries.push_back({i, work[i] / col.diagonal});
            }
            col.end = entries.size();
        }

        // After back substitution rhs[pivot[k]] holds x[order[k]]. Record
        // the permutation once so repeated Newton solves need no scratch.
        for (std::size_t k = 0; k < n; ++k) rank[columns[k].pivot] = plan.order[k];
        for (std::size_t i = 0; i < n; ++i) {
            while (rank[i] != i) {
                const auto j = rank[i];
                swaps.emplace_back(i, j);
                std::swap(rank[i], rank[j]);
            }
        }
        return true;
    }

    void solve(std::vector<Scalar>& rhs) const {
        for (const auto& col : columns) {
            for (auto p = col.lower; p < col.end; ++p)
                rhs[entries[p].row] -= entries[p].value * rhs[col.pivot];
        }
        for (auto k = columns.size(); k-- > 0;) {
            const auto& col = columns[k];
            rhs[col.pivot] /= col.diagonal;
            for (auto p = col.upper; p < col.lower; ++p)
                rhs[entries[p].row] -= entries[p].value * rhs[col.pivot];
        }
        for (auto [i, j] : swaps) std::swap(rhs[i], rhs[j]);
    }
};

} // namespace pm::adaptive::radau_detail
