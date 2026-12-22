#include "bound.hpp"
#include "fenwick.hpp"

#include <algorithm>
#include <bitset>
#include <stdexcept>
#include <utility>

namespace rankline {
namespace {

using Rows = std::vector<std::vector<int>>;

// Count unordered pairs of two-hop paths with a common root and endpoint.
// Only the maximum vertex of a rectangle under (degree, ID) visits both
// paths. Each edge scans its lower-degree endpoint, for O(E sqrt E) work.
template<typename Visitor>
void wedges(const Rows& adj, Visitor visit) {
    const auto lower = [&](int a, int b) {
        return adj[a].size() == adj[b].size() ? a < b : adj[a].size() < adj[b].size();
    };
    std::vector<int> seen(adj.size()), touched;
    for (int root = 0; root < static_cast<int>(adj.size()); ++root) {
        if (adj[root].size() < 2) continue;
        for (int middle : adj[root]) {
            if (!lower(middle, root)) continue;
            for (int end : adj[middle]) {
                if (!lower(end, root)) continue;
                if (!seen[end]) touched.push_back(end);
                visit(root, middle, end, seen[end]++);
            }
        }
        for (int v : touched) seen[v] = 0;
        touched.clear();
    }
}

// Each crossing belongs to exactly one of four classes, according to
// whether its source and target pairs share their respective SCCs. The
// fourth class (both pairs fixed) is counted exactly by fixed().
struct Classes {
    std::uint64_t same_source = 0, same_target = 0, separate = 0;
};

// A K2,2 on one boundary forces one crossing, whose four endpoints identify
// that rectangle uniquely. Incoming and outgoing copies never mix ranks.
void rectangles(Rows& adj, const std::vector<int>& group, const std::vector<int>& rank,
                std::vector<BoundCounts>& result, std::vector<Classes>& raw) {
    const int n = static_cast<int>(group.size());
    const auto block = [&](int v) { return group[v < n ? v : v - n]; };
    // Grouping middle vertices makes matching middle blocks consecutive.
    for (auto& row : adj)
        std::sort(row.begin(), row.end(), [&](int a, int b) { return block(a) < block(b); });
    std::vector<int> same(adj.size()), tag(adj.size());
    wedges(adj, [&](int root, int middle, int end, int previous) {
        const bool outgoing = root < n;
        const int r = outgoing ? rank[root] : rank[root - n] - 1;
        const int id = block(middle);
        const int matches = previous && tag[end] == id ? same[end] : 0;
        tag[end] = id;
        same[end] = matches + 1;
        result[r].rectangles += previous;
        auto& family = raw[r];
        if (block(root) == block(end)) {
            result[r].overlap += matches;
            (outgoing ? family.same_source : family.same_target) += previous - matches;
        } else {
            (outgoing ? family.same_target : family.same_source) += matches;
            family.separate += previous - matches;
        }
    });
}

// A projected edge records presence of a link, regardless of multiplicity.
// Duplicate contacts must not look like multiple distinct rectangle corners.
struct Projection {
    Rows adj;
    std::vector<int> boundary;

    explicit Projection(std::size_t vertices) : adj(vertices), boundary(vertices) {}

    void add(int a, int b, int r) {
        boundary[a] = boundary[b] = r;
        adj[a].push_back(b);
        adj[b].push_back(a);
    }

    void count(std::vector<Classes>& result, std::uint64_t Classes::*field) {
        for (auto& row : adj) {
            std::sort(row.begin(), row.end());
            row.erase(std::unique(row.begin(), row.end()), row.end());
        }
        wedges(adj, [&](int root, int, int, int previous) {
            result[boundary[root]].*field += previous;
        });
    }
};

// A pair of segments between the same two components crosses in every
// allowed order if and only if the visible member positions reverse. Coordinate
// compression keeps all Fenwick resets together linear in the link count.
std::uint64_t fixed(const std::vector<Edge>& edges, std::size_t first, std::size_t last,
                    std::vector<int>& targets, Frequencies& tree, const std::vector<int>& member) {
    targets.clear();
    for (std::size_t i = first; i < last; ++i) targets.push_back(member[edges[i].second]);
    std::sort(targets.begin(), targets.end());
    tree.reset(static_cast<int>(targets.size()));
    std::uint64_t inversions = 0;
    for (std::size_t i = first; i < last; ++i) {
        const auto at = std::lower_bound(targets.begin(), targets.end(), member[edges[i].second]);
        const int position = static_cast<int>(at - targets.begin());
        // Targets of the same source arrive in increasing order.
        // Equal targets and equal sources thus add no inversions.
        inversions += i - first - tree.below(position + 1);
        tree.add(position);
    }
    return inversions;
}

void grouped(std::vector<Edge>& edges, const Layout& layout, const std::vector<int>& rank,
             std::vector<BoundCounts>& result, const std::vector<Classes>& raw) {
    const auto& group = layout.component_of;
    const int n = static_cast<int>(group.size());
    std::vector<int> member(n);
    for (const auto& row : layout.components)
        for (int i = 0; i < int(row.size()); ++i) member[row[i]] = i;
    const auto within = [&](Edge p) { return Edge{member[p.first], member[p.second]}; };
    const auto key = [&](Edge p) { return std::make_pair(group[p.first], group[p.second]); };
    std::sort(edges.begin(), edges.end(), [&](Edge a, Edge b) {
        return key(a) == key(b) ? within(a) < within(b) : key(a) < key(b);
    });
    Projection source(n + edges.size()), target(n + edges.size()), separate(2 * n);
    Frequencies tree;
    std::vector<int> targets;
    for (std::size_t first = 0; first < edges.size();) {
        std::size_t last = first + 1;
        const auto pair = key(edges[first]);
        while (last < edges.size() && key(edges[last]) == pair) ++last;
        const auto [a, b] = pair;
        const int r = rank[edges[first].first];
        const bool many_a = layout.components[a].size() > 1;
        const bool many_b = layout.components[b].size() > 1;
        if (many_a && many_b && last > first + 1)
            result[r].fixed_pairs += fixed(edges, first, last, targets, tree, member);
        // The auxiliary vertex identifies the ordered pair of blocks.
        // Distinct source blocks cannot mix in the same-source projection,
        // and the dual restriction holds for the same-target projection.
        const int bundle = n + static_cast<int>(first);
        for (std::size_t i = first; i < last; ++i) {
            if (many_a) source.add(edges[i].first, bundle, r);
            if (many_b) target.add(bundle, edges[i].second, r);
        }
        separate.add(a, n + b, r);
        first = last;
    }
    std::vector<Classes> projected(result.size());
    source.count(projected, &Classes::same_source);
    target.count(projected, &Classes::same_target);
    separate.count(projected, &Classes::separate);

    // The two views of a given class can certify the same crossing. Take
    // their maximum within each class and then sum the disjoint classes.
    const auto extra = [](std::uint64_t x, std::uint64_t y) { return x > y ? x - y : 0; };
    for (std::size_t r = 0; r < result.size(); ++r) {
        const auto& p = projected[r];
        const auto& q = raw[r];
        result[r].group_bonus = extra(p.same_source, q.same_source)
                              + extra(p.same_target, q.same_target)
                              + extra(p.separate, q.separate);
    }
}

// A forced crossing has a source strictly earlier than the other source
// and a target strictly later than the other target. Propagating edge sets
// along the precedence DAG counts every such pair once, including indirect
// and branching rules. Work in tiles so storage is linear in real vertices.
void ordered_pairs(const Layout& layout, const std::vector<Edge>& edges,
                   const std::vector<int>& rank, std::vector<BoundCounts>& bounds) {
    if (edges.empty()) return;
    const auto& group = layout.component_of;
    const int n = static_cast<int>(group.size());
    Rows next(n);
    for (const auto& members : layout.components)
        for (std::size_t i = 1; i < members.size(); ++i)
            next[members[i - 1]].push_back(members[i]);
    for (auto [a, b] : layout.precedence) {
        if (group[a] == group[b]) continue;
        // A rule between any two members orders both entire SCC blocks.
        next[layout.components[group[a]].back()].push_back(layout.components[group[b]].front());
    }
    std::vector<int> order;
    for (const auto& row : layout.layers)
        for (int v : row) if (v < n) order.push_back(v);

    constexpr std::size_t width = 1024;
    using Tile = std::bitset<width>;
    // First half indexes source copies, second half target copies. Even
    // nodes with both incoming and outgoing arrows keep separate edge sets.
    std::vector<Tile> related(2 * n), corner(2 * n);
    for (std::size_t start = 0; start < edges.size(); start += width) {
        std::fill(related.begin(), related.end(), Tile{});
        std::fill(corner.begin(), corner.end(), Tile{});
        const std::size_t stop = std::min(start + width, edges.size());
        for (std::size_t i = start; i < stop; ++i) {
            const auto [a, b] = edges[i];
            related[a].set(i - start);
            related[n + b].set(i - start);
        }
        // For e=(a,b), a candidate (c,d) forms a rectangle iff both
        // (a,d) and (c,b) exist. Test those two opposite corners via
        // unions of incoming and outgoing edges before reachability.
        for (auto [a, b] : edges) {
            corner[a] |= related[n + b];
            corner[n + b] |= related[a];
        }
        // The current legal rows give a topological order of all rules.
        for (int a : order)
            for (int b : next[a]) related[n + b] |= related[n + a];
        for (auto it = order.rbegin(); it != order.rend(); ++it)
            for (int b : next[*it]) related[*it] |= related[b];
        // Remove the reflexive contribution at the original endpoint so
        // arrows sharing a source or target are never counted.
        for (std::size_t i = start; i < stop; ++i) {
            const auto [a, b] = edges[i];
            related[a].reset(i - start);
            related[n + b].reset(i - start);
        }
        for (auto [a, b] : edges) {
            auto& row = bounds[rank[a]];
            const auto forced = related[a] & related[n + b];
            row.order_pairs += forced.count();
            row.order_overlap += (forced & corner[a] & corner[n + b]).count();
        }
    }
    for (auto& row : bounds) {
        // SCC-internal fixed pairs and rectangle witnesses are already in
        // the base bound. Projected rectangles can overlap the remaining
        // pairs, so use the stronger bonus on this boundary.
        if (row.order_pairs < row.fixed_pairs || row.order_overlap < row.overlap)
            throw std::logic_error("missing fixed crossings in ordered bound");
        row.order_pairs -= row.fixed_pairs;
        row.order_overlap -= row.overlap;
        if (row.order_overlap > row.order_pairs)
            throw std::logic_error("invalid overlap in ordered bound");
        const auto extra = row.order_pairs - row.order_overlap;
        if (extra > row.group_bonus) row.order_bonus = extra - row.group_bonus;
    }
}

}  // namespace

CrossingBound crossing_bound(const Layout& layout) {
    const auto& group = layout.component_of;
    const int n = static_cast<int>(group.size());
    std::vector<int> rank(n);
    for (int r = 0; r < static_cast<int>(layout.layers.size()); ++r)
        for (int v : layout.layers[r]) if (v < n) rank[v] = r;

    Rows adj(2*n);
    const bool has_groups = group.size() != layout.components.size();
    std::vector<Edge> bundled;
    for (const auto& path : layout.paths) {
        // A private routing vertex has degree one on either boundary and
        // no fixed-order partner. Neither witness can use its segments.
        if (path.size() != 2) continue;
        const int a = path.front(), b = path.back();
        if (group[a] == group[b]) continue;
        adj[a].push_back(b + n);
        adj[b + n].push_back(a);
        if (has_groups || !layout.precedence.empty()) bundled.emplace_back(a, b);
    }
    CrossingBound bound;
    bound.boundaries.resize(layout.layers.size() - 1);
    std::vector<Classes> raw(bound.boundaries.size());
    rectangles(adj, group, rank, bound.boundaries, raw);
    if (has_groups) grouped(bundled, layout, rank, bound.boundaries, raw);
    if (!layout.precedence.empty()) ordered_pairs(layout, bundled, rank, bound.boundaries);
    for (const auto& row : bound.boundaries) {
        if (row.overlap > std::min(row.fixed_pairs, row.rectangles))
            throw std::logic_error("invalid overlap in crossing bound");
        bound.rectangles += row.rectangles;
        bound.fixed_pairs += row.fixed_pairs;
        bound.overlap += row.overlap;
        bound.group_bonus += row.group_bonus;
        bound.order_pairs += row.order_pairs;
        bound.order_overlap += row.order_overlap;
        bound.order_bonus += row.order_bonus;
    }
    if (bound.total() > layout.crossings_after)
        throw std::logic_error("crossing bound exceeds measured count");
    return bound;
}

}  // namespace rankline
