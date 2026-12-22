#include "cycle_span.hpp"

#include <algorithm>
#include <cstdlib>
#include <functional>
#include <limits>
#include <numeric>
#include <queue>
#include <stdexcept>

namespace rankline {
namespace {

using Row = std::vector<int>;
using Rows = std::vector<Row>;

struct Problem {
    // Local IDs follow the original node ID order. Reciprocal links
    // contribute twice to both span and cut width. Loops contribute zero.
    int n;
    const std::vector<Edge>& links;
    Rows adjacent, later;
    Row indegree;

    Problem(int count, const std::vector<Edge>& edges, const std::vector<Edge>& rules)
        : n(count), links(edges), adjacent(n), later(n), indegree(n) {
        for (const auto& [u, v] : links) {
            adjacent[u].push_back(v);
            adjacent[v].push_back(u);
        }
        for (const auto& [u, v] : rules) {
            later[u].push_back(v);
            ++indegree[v];
        }
        for (auto& row : adjacent) std::sort(row.begin(), row.end());
        for (auto& row : later) std::sort(row.begin(), row.end());
    }

    static Row positions(const Row& order) {
        Row index(order.size());
        for (int i = 0; i < int(order.size()); ++i) index[order[i]] = i;
        return index;
    }

    std::uint64_t span(const Row& order) const {
        const Row at = positions(order);
        std::uint64_t sum = 0;
        for (const auto& [a, b] : links) sum += std::abs(at[a] - at[b]);
        return sum;
    }

    Row legal(const Row& preference) const {
        const auto key = positions(preference);
        auto degree = indegree;
        std::priority_queue<int, Row, std::greater<int>> ready;
        for (int i = 0; i < n; ++i) if (!degree[i]) ready.push(key[i]);
        Row order;
        while (!ready.empty()) {
            const int v = preference[ready.top()];
            ready.pop();
            order.push_back(v);
            for (int u : later[v]) if (!--degree[u]) ready.push(key[u]);
        }
        if (int(order.size()) != n) throw std::runtime_error("cyclic --before rules within an SCC");
        return order;
    }

    // Every directed link pays one unit at every cut separating its
    // endpoints. The price of a prefix therefore depends only on its set.
    // Keeping the first minimizing next vertex gives lexicographic ties.
    Row exact() const {
        Row needs(n);
        for (int u = 0; u < n; ++u) for (int v : later[u]) needs[v] |= 1 << u;
        const int all = (1 << n) - 1;
        Row cut(all + 1), cost(all + 1), choice(all);
        for (int mask = 1; mask <= all; ++mask) {
            int v = 0;
            while (!(mask & (1 << v))) ++v;
            const int rest = mask ^ (1 << v);
            int width = cut[rest] + int(adjacent[v].size());
            for (int u : adjacent[v]) if (rest & (1 << u)) width -= 2;
            cut[mask] = width;
        }
        for (int mask = all - 1; mask >= 0; --mask) {
            int best = std::numeric_limits<int>::max();
            for (int v = 0; v < n; ++v) {
                const int bit = 1 << v;
                if ((mask & bit) || (needs[v] & ~mask)) continue;
                if (cost[mask | bit] < best) {
                    best = cost[mask | bit];
                    choice[mask] = v;
                }
            }
            if (best == std::numeric_limits<int>::max())
                throw std::logic_error("no legal SCC continuation");
            cost[mask] = cut[mask] + best;
        }
        Row order;
        for (int mask = 0; mask != all; mask |= 1 << choice[mask]) order.push_back(choice[mask]);
        return order;
    }

    // left[v] counts incident links to earlier members. For adjacent a,b,
    // only their mutual links switch sides, and those lengths stay one.
    // This lets even a high-degree hub move without rescanning its links.
    void improve(Row& order) const {
        const Row at = positions(order);
        Row left(n);
        for (const auto& [u, v] : links) ++left[at[u] < at[v] ? v : u];
        for (int pass = 0; pass < 6; ++pass) {
            bool changed = false;
            for (int k = 0; k + 1 < n; ++k) {
                const int i = pass % 2 ? n - 2 - k : k;
                const int a = order[i], b = order[i + 1];
                if (std::binary_search(later[a].begin(), later[a].end(), b)) continue;
                const auto range = std::equal_range(adjacent[a].begin(), adjacent[a].end(), b);
                const int shared = int(range.second - range.first);
                const int delta = 2 * (left[a] - left[b] + shared)
                                + int(adjacent[b].size()) - int(adjacent[a].size());
                if (delta >= 0) continue;
                left[a] += shared;
                left[b] -= shared;
                std::swap(order[i], order[i + 1]);
                changed = true;
            }
            if (!changed) break;
        }
    }

    // Try a degree-ordered breadth-first walk and its reversal from each
    // end of an approximate diameter. Preserve the legal baseline as a
    // candidate, so a poor seed cannot make the span larger.
    Row heuristic(Row best) const {
        auto best_span = span(best);
        const auto test = [&](const Row& seed) {
            Row candidate = legal(seed);
            improve(candidate);
            const auto length = span(candidate);
            if (length < best_span || (length == best_span && candidate < best)) {
                best = std::move(candidate);
                best_span = length;
            }
        };
        test(best);
        const auto less = [&](int a, int b) {
            if (adjacent[a].size() != adjacent[b].size()) return adjacent[a].size() < adjacent[b].size();
            return a < b;
        };
        Rows neighbors = adjacent;
        for (auto& row : neighbors) std::sort(row.begin(), row.end(), less);
        int root = *std::min_element(best.begin(), best.end(), less);
        for (int pass = 0; pass < 2; ++pass) {
            Row queue{root};
            std::vector<bool> seen(n);
            seen[root] = true;
            for (std::size_t i = 0; i < queue.size(); ++i)
                for (int v : neighbors[queue[i]]) if (!seen[v]) {
                    seen[v] = true;
                    queue.push_back(v);
                }
            if (int(queue.size()) != n) throw std::logic_error("disconnected SCC");
            root = queue.back();
            test(queue);
            std::reverse(queue.begin(), queue.end());
            test(queue);
        }
        return best;
    }
};

}  // namespace

CycleSpan compact_cycles(Components& groups, const std::vector<Edge>& edges,
                         const std::vector<Edge>& before) {
    const int count = int(groups.components.size()), n = int(groups.component_of.size());
    std::vector<std::vector<Edge>> links(count), rules(count);
    Row local(n);
    for (int c = 0; c < count; ++c) {
        const auto& members = groups.components[c];
        for (int i = 0; i < int(members.size()); ++i) local[members[i]] = i;
    }
    for (auto [u, v] : edges) {
        if (u < 0 || v < 0 || u >= n || v >= n) throw std::invalid_argument("invalid edge endpoint");
        const int c = groups.component_of[u];
        if (u != v && groups.component_of[v] == c) links[c].emplace_back(local[u], local[v]);
    }
    for (auto [u, v] : before) {
        if (u < 0 || v < 0 || u >= n || v >= n) throw std::runtime_error("unknown --before node");
        if (u == v) throw std::runtime_error("--before requires two distinct nodes");
        const int c = groups.component_of[u];
        if (groups.component_of[v] == c) rules[c].emplace_back(local[u], local[v]);
    }

    CycleSpan result;
    for (int c = 0; c < count; ++c) {
        auto& members = groups.components[c];
        if (members.size() < 2) continue;
        const int k = int(members.size());
        const Problem problem(k, links[c], rules[c]);
        Row canonical(k);
        std::iota(canonical.begin(), canonical.end(), 0);
        const auto baseline = problem.legal(canonical);
        const bool exact = k <= exact_cycle_limit;
        const auto order = exact ? problem.exact() : problem.heuristic(baseline);
        const auto initial = problem.span(baseline), final = problem.span(order);
        result.before += initial;
        result.after += final;
        result.components.push_back({c, initial, final, exact});
        Row reordered;
        reordered.reserve(k);
        for (int v : order) reordered.push_back(members[v]);
        members = std::move(reordered);
    }
    return result;
}

}  // namespace rankline
