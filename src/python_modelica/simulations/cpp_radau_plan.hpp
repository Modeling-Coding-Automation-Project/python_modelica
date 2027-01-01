#pragma once

#include "cpp_sparse_lu.hpp"
#include <array>
#include <memory>
#include <tuple>

namespace pm::adaptive::radau_detail {

// The topology is shared by every Jacobian of one ODE, including both
// shifted systems. Only the latest coloring depends on the evaluation point.
class JacobianPlan {
public:
    using Indices = SparsePlan::Indices;
    using Rows = std::vector<Indices>;
    using Gate = std::tuple<std::size_t, std::array<double, 3>, double, Indices, Indices>;

    struct Coloring {
        Rows groups;
        std::vector<bool> enabled;
        std::vector<bool> nearby;
    };

    const std::size_t n;
    SparsePlan pattern;

    bool sparse() const { return !pattern.order.empty(); }

private:
    struct Contact {
        std::size_t position;
        std::array<double, 3> center;
        double radius;
        Indices entries;

        bool possible(const Vector& y, double atol) const {
            // Bound even simultaneous perturbations and the wider retry.
            // The largest multiplier used by Jacobian is 10 * 2^-13.
            double distance = 0., scale = 0.;
            for (std::size_t i = 0; i < 3; ++i) {
                const double x = y[position + i];
                distance += (x - center[i]) * (x - center[i]);
                const double size = std::max(atol, std::abs(x));
                scale += size * size;
            }
            const double limit = radius + .002 * std::sqrt(scale) + 1e-10 * (1. + radius);
            return !(distance > limit * limit);
        }
    };

    std::vector<Contact> contacts;
    mutable std::shared_ptr<const Coloring> last;

    // Greedy column coloring on the bipartite sparsity graph. Mark colors
    // through incident rows instead of materializing the graph of J^T J.
    void color(Coloring& result) const {
        const auto& offsets = pattern.offsets;
        const auto& rows = pattern.rows;
        Indices order(n), degree(n), forbidden(n, n);
        std::iota(order.begin(), order.end(), std::size_t{0});
        Indices width(n);
        for (std::size_t j = 0; j < n; ++j) {
            for (auto p = offsets[j]; p < offsets[j+1]; ++p) {
                if (!result.enabled[p]) continue;
                ++degree[j];
                ++width[rows[p]];
            }
        }
        // One fully coupled equation already requires a color per state.
        if (std::find(width.begin(), width.end(), n) != width.end()) {
            for (auto j : order) result.groups.push_back({j});
            return;
        }
        std::stable_sort(order.begin(), order.end(),
                         [&](auto a, auto b) { return degree[a] > degree[b]; });
        Rows used(n);
        for (auto j : order) {
            if (!degree[j]) break;
            for (auto p = offsets[j]; p < offsets[j+1]; ++p)
                if (result.enabled[p])
                    for (auto c : used[rows[p]]) forbidden[c] = j;
            std::size_t c = 0;
            while (forbidden[c] == j) ++c;
            if (c == result.groups.size()) result.groups.emplace_back();
            result.groups[c].push_back(j);
            for (auto p = offsets[j]; p < offsets[j+1]; ++p)
                if (result.enabled[p]) used[rows[p]].push_back(c);
        }
    }

public:
    explicit JacobianPlan(const Rows& dependencies, const std::vector<Gate>& gates)
        : n(dependencies.size()) {
        auto& offsets = pattern.offsets;
        auto& rows = pattern.rows;
        offsets.resize(n+1);
        Rows columns(n);
        for (std::size_t i = 0; i < n; ++i) {
            for (auto j : dependencies[i]) {
                if (j >= n) throw Failure("Invalid Radau dependency");
                auto& column = columns[j];
                if (column.empty() || column.back() != i) column.push_back(i);
            }
        }
        for (std::size_t j = 0; j < n; ++j) {
            rows.insert(rows.end(), columns[j].begin(), columns[j].end());
            offsets[j+1] = rows.size();
        }
        // Dense elimination has less bookkeeping for small or dense systems.
        if (n >= 16 && rows.size() <= .35 * n * n)
            pattern.analyze();
        for (const auto& [x, center, radius, outputs, inputs] : gates) {
            if (x >= n || n-x < 3 || !(radius >= 0.)) throw Failure("Invalid Radau contact bound");
            Contact contact{x, center, radius, {}};
            for (auto j : inputs) {
                if (j >= n) throw Failure("Invalid Radau contact column");
                const auto& column = columns[j];
                for (auto i : outputs) {
                    const auto it = std::lower_bound(column.begin(), column.end(), i);
                    if (it == column.end() || *it != i) throw Failure("Invalid Radau contact row");
                    contact.entries.push_back(offsets[j] + (it - column.begin()));
                }
            }
            contacts.push_back(std::move(contact));
        }
        if (contacts.empty()) coloring({}, 0.);
    }

    std::shared_ptr<const Coloring> coloring(const Vector& y, double atol) const {
        std::vector<bool> nearby;
        nearby.reserve(contacts.size());
        for (const auto& contact : contacts) nearby.push_back(contact.possible(y, atol));
        if (last && last->nearby == nearby) return last;
        auto result = std::make_shared<Coloring>();
        result->nearby = std::move(nearby);
        result->enabled.assign(pattern.rows.size(), true);
        // Multiple potential contacts can contribute to the same entry.
        for (const auto& contact : contacts)
            for (auto p : contact.entries) result->enabled[p] = false;
        for (std::size_t k = 0; k < contacts.size(); ++k)
            if (result->nearby[k])
                for (auto p : contacts[k].entries) result->enabled[p] = true;
        color(*result);
        return last = result;
    }

    std::size_t colors() const { return last ? last->groups.size() : 0; }
};

} // namespace pm::adaptive::radau_detail
