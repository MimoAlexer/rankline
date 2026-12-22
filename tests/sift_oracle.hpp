#pragma once

#include "layout.hpp"

#include <algorithm>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {

using namespace rankline;
using Row = std::vector<int>;
using Rows = std::vector<Row>;
using Edges = std::vector<Edge>;
using Count = std::uint64_t;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

Row join(const Rows& blocks) {
    Row row;
    for (const auto& b : blocks) row.insert(row.end(), b.begin(), b.end());
    return row;
}

// Small-graph oracle. Materialize every possible insertion, check the
// original member rules and recount all segment pairs from scratch.
struct Oracle {
    const Layout& base;
    Rows rows;
    Edges segments;
    Row rank, slot;
    Count total = 0, trials = 0, moves = 0;
    static constexpr Count invalid = std::numeric_limits<Count>::max();

    explicit Oracle(const Layout& l) : base(l), rows(l.layers) {
        std::size_t size = 0;
        for (const auto& row : rows) size += row.size();
        rank.resize(size);
        slot.resize(size);
        for (int r = 0; r < static_cast<int>(rows.size()); ++r)
            for (int v : rows[r]) rank[v] = r;
        for (const auto& path : l.paths)
            for (std::size_t i = 1; i < path.size(); ++i)
                if (rank[path[i-1]] != rank[path[i]]) segments.emplace_back(path[i-1], path[i]);
        total = score();
        check(total == l.crossings_after, "initial oracle count");
    }

    Count score() {
        for (const auto& row : rows)
            for (int i = 0; i < static_cast<int>(row.size()); ++i) slot[row[i]] = i;
        for (auto [a, b] : base.precedence)
            if (slot[a] >= slot[b]) return invalid;
        Count crossings = 0;
        for (std::size_t i = 0; i < segments.size(); ++i) {
            auto [u, v] = segments[i];
            for (std::size_t j = 0; j < i; ++j) {
                auto [a, b] = segments[j];
                if (rank[u] == rank[a] && (slot[u]-slot[a]) * (slot[v]-slot[b]) < 0)
                    ++crossings;
            }
        }
        return crossings;
    }

    void row(std::size_t r, int radius) {
        Rows blocks;
        for (int v : rows[r]) {
            if (v >= static_cast<int>(base.component_of.size())) blocks.push_back({v});
            else {
                const auto& group = base.components[base.component_of[v]];
                if (group.front() == v) blocks.push_back(group);
            }
        }
        check(join(blocks) == rows[r], "split SCC block");
        const auto snapshot = blocks;
        for (const auto& block : snapshot) {
            const auto at = std::find(blocks.begin(), blocks.end(), block);
            const int from = static_cast<int>(at - blocks.begin());
            Rows best = blocks;
            // Nearer candidates first, then the left side for equal distances.
            for (int d = 1; d <= radius; ++d) for (int to : {from-d, from+d}) {
                if (to < 0 || to >= static_cast<int>(blocks.size())) continue;
                auto candidate = blocks;
                candidate.erase(candidate.begin() + from);
                candidate.insert(candidate.begin() + to, block);
                rows[r] = join(candidate);
                const auto cost = score();
                if (cost == invalid) continue;
                ++trials;
                if (cost < total) {
                    total = cost;
                    best = std::move(candidate);
                }
            }
            if (blocks != best) ++moves;
            blocks = std::move(best);
            rows[r] = join(blocks);
        }
    }
};

}  // namespace
