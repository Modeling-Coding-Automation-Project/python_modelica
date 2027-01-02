#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <limits>
#include <utility>
#include <vector>

namespace pm::mesh {

using V = std::array<double, 3>;
using Tri = std::array<V, 3>;

class Bvh {
    struct Node {
        V low, high;
        int first = 0, last = 0;

        void expand(const V &a, const V &b) {
            for (int i = 0; i < 3; ++i) {
                low[i] = std::min(low[i], a[i]);
                high[i] = std::max(high[i], b[i]);
            }
        }

        double distance(const V &a, const V &b) const {
            double square = 0.;
            for (int i = 0; i < 3; ++i) {
                const double gap = std::max({0., low[i] - b[i], a[i] - high[i]});
                square += gap * gap;
            }
            return std::sqrt(square);
        }
    };

    // Triangles retain their input indices. Each branch stores a range in
    // children containing either two subtrees or up to eight triangles.
    std::vector<Node> nodes;
    std::vector<int> children;

    int build(int first, int last, const std::vector<V> &centers) {
        Node box = nodes[children[first]];
        const V &point = centers[children[first]];
        Node spread{point, point};
        for (int k = first + 1; k < last; ++k) {
            const int i = children[k];
            box.expand(nodes[i].low, nodes[i].high);
            spread.expand(centers[i], centers[i]);
        }
        if (last - first > 8) {
            int axis = 0;
            for (int i = 1; i < 3; ++i)
                if (spread.high[i] - spread.low[i] > spread.high[axis] - spread.low[axis])
                    axis = i;
            const int mid = first + (last - first) / 2;
            auto start = children.begin();
            std::nth_element(start + first, start + mid, start + last, [&](int a, int b) {
                const double x = centers[a][axis], y = centers[b][axis];
                return x == y ? a < b : x < y;
            });
            const int left = build(first, mid, centers);
            const int right = build(mid, last, centers);
            first = static_cast<int>(children.size());
            children.push_back(left);
            children.push_back(right);
            last = first + 2;
        }
        box.first = first;
        box.last = last;
        nodes.push_back(box);
        return static_cast<int>(nodes.size()) - 1;
    }

public:
    using Entry = std::pair<double, int>;
    using Overflow = std::vector<Entry>;

    explicit Bvh(const std::vector<Tri> &triangles) {
        const int count = static_cast<int>(triangles.size());
        nodes.reserve(count + count / 2);
        children.reserve(count + count / 2);
        std::vector<V> centers(count);
        for (int i = 0; i < count; ++i) {
            const auto &t = triangles[i];
            Node box{t[0], t[0]};
            box.expand(t[1], t[1]);
            box.expand(t[2], t[2]);
            for (int j = 0; j < 3; ++j)
                centers[i][j] = (box.low[j] + box.high[j]) / 2;
            nodes.push_back(box);
            children.push_back(i);
        }
        if (count)
            build(0, count, centers);
    }

    template <class Visit>
    double query(const V &low, const V &high, Visit &&visit,
                 double limit = std::numeric_limits<double>::infinity(),
                 Overflow *workspace = nullptr) const {
        if (nodes.empty())
            return limit;
        // Heap order (distance, original index) resolves exact seam ties.
        // Most searches fit inline. Retain a larger heap across native stages
        // when many triangles overlap the same moving shape.
        std::array<Entry, 64> local;
        Overflow spill;
        auto &extra = workspace ? *workspace : spill;
        auto *heap = local.data();
        std::size_t count = 0, capacity = local.size();
        auto push = [&](double gap, int index) {
            if (count == capacity) {
                if (extra.size() < 2 * capacity)
                    extra.resize(2 * capacity);
                if (capacity == local.size())
                    std::copy(local.begin(), local.end(), extra.begin());
                heap = extra.data();
                capacity = extra.size();
            }
            heap[count++] = {gap, index};
            std::push_heap(heap, heap + count, std::greater<Entry>{});
        };
        push(nodes.back().distance(low, high), static_cast<int>(nodes.size()) - 1);
        while (count) {
            // A deeper penetration can occur in any overlapping box.
            const double cutoff = std::max(0., limit) + 1e-12;
            const auto [gap, index] = heap[0];
            if (gap > cutoff)
                break;
            std::pop_heap(heap, heap + count--, std::greater<Entry>{});
            const auto &node = nodes[index];
            if (node.first == node.last) {
                limit = std::min(limit, static_cast<double>(visit(index)));
                continue;
            }
            for (int k = node.first; k < node.last; ++k) {
                const int child = children[k];
                const double distance = nodes[child].distance(low, high);
                if (distance <= cutoff)
                    push(distance, child);
            }
        }
        return limit;
    }
};

} // namespace pm::mesh
