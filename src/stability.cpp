#include "stability.hpp"
#include "fenwick.hpp"

#include <algorithm>
#include <tuple>

namespace rankline {
namespace {

// Canonical external IDs let the two revisions be matched in linear time.
std::vector<int> matches(const Graph& before, const Graph& after) {
    std::vector<int> current(before.nodes.size(), -1);
    std::size_t j = 0;
    for (std::size_t i = 0; i < before.nodes.size(); ++i) {
        const auto& id = before.nodes[i].id;
        while (j < after.nodes.size() && after.nodes[j].id < id) ++j;
        if (j < after.nodes.size() && after.nodes[j].id == id) current[i] = static_cast<int>(j);
    }
    return current;
}

struct Position { int rank, slot; };

std::vector<Position> positions(const Layout& layout, std::size_t n) {
    std::vector<Position> result(n);
    for (int r = 0; r < static_cast<int>(layout.layers.size()); ++r) {
        int index = 0;
        for (int v : layout.layers[r]) {
            if (v < static_cast<int>(n)) result[v] = {r, index++};
        }
    }
    return result;
}

}  // namespace

SavedOrder alignment(const Graph& before, const Layout& old_layout, const Graph& after) {
    const auto current = matches(before, after);
    // A chain is identified by the original first member, including when
    // that member is no longer present. A lone node carries no pair.
    std::vector<std::pair<int, std::vector<int>>> chains;
    const auto n = static_cast<int>(before.nodes.size());
    SavedOrder result;
    for (const auto& row : old_layout.layers) {
        std::vector<int> real;
        for (int v : row) if (v < n) real.push_back(v);
        if (real.size() < 2) continue;
        auto& chain = chains.emplace_back(real.front(), std::vector<int>{}).second;
        for (int v : real) {
            if (current[v] < 0) result.missing.push_back(before.nodes[v].id);
            else {
                chain.push_back(current[v]);
                ++result.matched;
            }
        }
    }
    std::sort(result.missing.begin(), result.missing.end());
    std::sort(chains.begin(), chains.end());
    for (auto& item : chains) result.chains.push_back(std::move(item.second));
    return result;
}

Stability stability(const Graph& before, const Layout& old_layout,
                    const Graph& after, const Layout& new_layout) {
    const auto current = matches(before, after);
    const auto old = positions(old_layout, before.nodes.size());
    const auto now = positions(new_layout, after.nodes.size());
    Stability result;
    using RankPair = std::pair<int, int>;
    using Record = std::tuple<RankPair, int, int, std::size_t>;
    std::vector<Record> rows;
    for (std::size_t i = 0; i < current.size(); ++i) {
        if (current[i] < 0) continue;
        const auto a = old[i], b = now[current[i]];
        ++result.shared_nodes;
        if (a.rank != b.rank) result.moved_layers.push_back({before.nodes[i].id, a.rank, b.rank});
        rows.emplace_back(RankPair{a.rank, b.rank}, a.slot, b.slot, i);
    }

    // Sorting by old rank, new rank, then old position makes each group's
    // reversed pairs exactly the strict inversions of its new positions.
    std::sort(rows.begin(), rows.end());
    Frequencies seen;
    std::vector<int> slots;
    for (std::size_t first = 0; first < rows.size();) {
        std::size_t end = first + 1;
        while (end < rows.size() && std::get<0>(rows[first]) == std::get<0>(rows[end])) ++end;
        const auto count = static_cast<std::uint64_t>(end - first);
        result.comparable_pairs += count * (count - 1) / 2;
        if (count > 1) {
            // A new rank can combine pieces of many old ranks. Compress
            // each group's positions so resets stay linear in shared IDs.
            slots.clear();
            for (auto i = first; i < end; ++i) {
                const auto& [ranks, old_slot, new_slot, id] = rows[i];
                // Every sequence with an inversion has an adjacent drop.
                // Capture the first one before sorting the new positions.
                if (!result.witness && !slots.empty() && slots.back() > new_slot) {
                    const auto previous = std::get<3>(rows[i - 1]);
                    result.witness = ReversedPair{before.nodes[previous].id, before.nodes[id].id,
                                                  ranks.first, ranks.second};
                }
                slots.push_back(new_slot);
            }
            std::sort(slots.begin(), slots.end());
            seen.reset(static_cast<int>(count));
            for (auto i = first; i < end; ++i) {
                const auto slot = std::lower_bound(slots.begin(), slots.end(), std::get<2>(rows[i]));
                const int position = static_cast<int>(slot - slots.begin());
                result.inversions += i - first - seen.below(position + 1);
                seen.add(position);
            }
        }
        first = end;
    }
    return result;
}

}  // namespace rankline
