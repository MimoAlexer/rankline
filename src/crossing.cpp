#include "crossing.hpp"
#include "fenwick.hpp"

#include <algorithm>
#include <stdexcept>

namespace rankline {
namespace {

using Rows = std::vector<std::vector<int>>;
struct Segment { int target, edge; };
using Segments = std::vector<std::vector<Segment>>;

Rows canonical(const Layout& layout, int vertices) {
    std::vector<int> rank(vertices);
    for (std::size_t r = 0; r < layout.layers.size(); ++r)
        for (int v : layout.layers[r]) rank[v] = static_cast<int>(r);
    Rows rows(layout.layers.size());
    // SCCs follow their least member. Real IDs inside a group need not be
    // consecutive. Virtual IDs already follow the original input edge order.
    for (const auto& members : layout.components) {
        auto& row = rows[rank[members.front()]];
        row.insert(row.end(), members.begin(), members.end());
    }
    for (int v = static_cast<int>(layout.component_of.size()); v < vertices; ++v)
        rows[rank[v]].push_back(v);
    return rows;
}

std::uint64_t measure(const Rows& rows, const Segments& outgoing,
                      CrossingDetails& result, bool initial) {
    std::vector<int> position(outgoing.size());
    for (const auto& row : rows)
        for (std::size_t i = 0; i < row.size(); ++i) position[row[i]] = static_cast<int>(i);

    Frequencies tree;
    CrossingPage* page = !initial && result.pairs && result.pairs->remaining ? &*result.pairs : nullptr;
    std::uint64_t skip = page ? page->offset : 0;
    // At a target, paths arrive in source-slot then path-index order.
    Rows incoming;
    const auto field = initial ? &Counts::before : &Counts::after;
    std::uint64_t total = 0;
    for (std::size_t r = 0; r + 1 < rows.size(); ++r) {
        auto& boundary = result.boundaries[r];
        const int width = static_cast<int>(rows[r + 1].size());
        int emitted = 0, maximum = -1, witness = -1;
        if (page) {
            incoming.clear();
            incoming.resize(width);
        }
        tree.reset(width);
        // Attribute every pair to its later source, counting the crossing
        // once for the boundary. Batch insertions exclude shared sources.
        for (int u : rows[r]) {
            for (auto [v, edge] : outgoing[u]) {
                const int count = emitted - tree.below(position[v] + 1);
                result.edges[edge].*field += count;
                boundary.*field += count;
                if (!initial && count > 0 && boundary.example.first < 0)
                    boundary.example = {witness, edge};
                if (!page) continue;
                // The last 'count' items in target order all cross this
                // segment. Jump directly to the requested subrange.
                if (skip >= static_cast<std::uint64_t>(count)) {
                    skip -= count;
                    continue;
                }
                const int first = emitted - count + static_cast<int>(skip);
                skip = 0;
                for (int i = first; i < emitted; ++i) {
                    const auto [target, slot] = tree.locate(i);
                    page->items.push_back({static_cast<int>(r), {incoming[target][slot], edge}});
                    --page->remaining;
                    if (static_cast<int>(page->items.size()) == page->limit) {
                        page = nullptr;
                        break;
                    }
                }
            }
            for (auto [v, edge] : outgoing[u]) {
                tree.add(position[v]);
                if (page) incoming[position[v]].push_back(edge);
                ++emitted;
                if (position[v] > maximum) {
                    maximum = position[v];
                    witness = edge;
                }
            }
        }
        total += boundary.*field;
        // The reverse sweep credits the other path. Strictly smaller targets
        // again exclude coincident endpoints. Only the forward sweep records pairs.
        tree.reset(width);
        for (auto it = rows[r].rbegin(); it != rows[r].rend(); ++it) {
            for (auto segment : outgoing[*it])
                result.edges[segment.edge].*field += tree.below(position[segment.target]);
            for (auto segment : outgoing[*it]) tree.add(position[segment.target]);
        }
    }
    return total;
}

}  // namespace

CrossingDetails crossing_details(const Layout& layout, int limit, std::uint64_t offset) {
    if (limit < 0 || limit > maximum_crossing_pairs || (!limit && offset))
        throw std::invalid_argument("invalid crossing pair page");
    int vertices = 0;
    for (const auto& row : layout.layers) vertices += static_cast<int>(row.size());
    Segments outgoing(vertices);
    for (std::size_t e = 0; e < layout.paths.size(); ++e) {
        const auto& path = layout.paths[e];
        if (layout.component_of[path.front()] == layout.component_of[path.back()]) continue;
        for (std::size_t i = 1; i < path.size(); ++i)
            outgoing[path[i - 1]].push_back({path[i], static_cast<int>(e)});
    }
    CrossingDetails details;
    details.boundaries.resize(layout.layers.size() - 1);
    details.edges.resize(layout.paths.size());
    if (limit) {
        const auto available = layout.crossings_after - std::min(layout.crossings_after, offset);
        details.pairs = CrossingPage{limit, offset, available, {}};
        details.pairs->items.reserve(std::min<std::uint64_t>(limit, available));
    }
    auto before = layout.initial_layers.empty()
        ? measure(canonical(layout, vertices), outgoing, details, true)
        : measure(layout.initial_layers, outgoing, details, true);
    auto after = measure(layout.layers, outgoing, details, false);
    if (before != layout.crossings_before || after != layout.crossings_after)
        throw std::logic_error("crossing counts disagree with layout");
    return details;
}

}  // namespace rankline
