#include "bound.hpp"
#include "crossing.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>

using namespace rankline;

int main() {
    // A bidirectional path has exactly two minimum-span arrangements.
    // IDs from different paths interleave. Neither arrangement agrees
    // with ID order. Alternate hard constraints to exercise both ties.
    const std::vector<int> a{2, 0, 6, 4}, b{3, 1, 7, 5};
    std::vector<Edge> base;
    for (const auto& path : {a, b}) for (int i = 1; i < 4; ++i) {
        base.emplace_back(path[i - 1], path[i]);
        base.emplace_back(path[i], path[i - 1]);
    }
    for (int mask = 0; mask < 65536; ++mask) {
        auto first = a, second = b;
        auto links = base;
        std::vector<Edge> rules;
        if (mask & 1) { rules.emplace_back(4, 2); std::reverse(first.begin(), first.end()); }
        if (mask & 2) { rules.emplace_back(5, 3); std::reverse(second.begin(), second.end()); }
        const auto has = [&](int u, int v) { return mask & (1 << (4 * u + v)); };
        for (int i = 0; i < 4; ++i)
            for (int j = 0; j < 4; ++j)
                if (has(i, j)) links.emplace_back(first[i], second[j]);
        std::sort(links.begin(), links.end());

        // Count pairs directly in the known legal orders. Because each
        // rank has just one block, every inversion is unavoidable.
        std::uint64_t count = 0;
        for (int i = 0; i < 4; ++i) for (int j = 0; j < 4; ++j)
            for (int k = i + 1; k < 4; ++k) for (int l = 0; l < j; ++l)
                if (has(i, j) && has(k, l)) ++count;
        const auto graph = layout(8, links, 0, 0, rules, {}, 0, false, {}, 1, true);
        if (graph.components != std::vector<std::vector<int>>{first, second} ||
            graph.cycle_span->after != 12) throw std::runtime_error("unexpected SCC order");
        const auto lower = crossing_bound(graph);
        const auto details = crossing_details(graph, 64);
        if (graph.crossings_before != count || graph.crossings_after != count ||
            lower.fixed_pairs != count || lower.total() != count ||
            details.pairs->items.size() != count)
            throw std::runtime_error("certificate or attribution disagrees with visible order");
    }
    std::cout << "Cycle span bounds passed on 65536 interleaved four-by-four graphs\n";
}
