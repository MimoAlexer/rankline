#include "compact.hpp"

#include <algorithm>
#include <stdexcept>

namespace rankline {
namespace {

using Rows = std::vector<std::vector<int>>;

std::uint64_t routing(const Rows& next, const std::vector<int>& rank) {
    std::uint64_t count = 0;
    for (int u = 0; u < static_cast<int>(next.size()); ++u) {
        for (int v : next[u]) {
            if (rank[v] <= rank[u]) throw std::logic_error("infeasible rank compaction");
            count += rank[v] - rank[u] - 1;
        }
    }
    return count;
}

// Every positive-balance component benefits from moving later. Its tight
// successors would have to move too. Propagate a safe lower bound backward
// until a negative-balance vertex could offset the benefit. Nothing here
// goes beyond the earliest optimal assignment. See docs/ranks.md.
void warm_start(const Rows& next, const std::vector<int>& order, int limit,
                const std::vector<int>& balance, std::vector<int>& rank) {
    auto bound = rank;
    for (auto i = order.rbegin(); i != order.rend(); ++i) {
        const int u = *i;
        if (balance[u] < 0) continue;
        bound[u] = limit;
        for (int v : next[u]) bound[u] = std::min(bound[u], bound[v] - 1);
    }
    for (int u : order) {
        if (balance[u] > 0) rank[u] = std::max(rank[u], bound[u]);
        for (int v : next[u]) rank[v] = std::max(rank[v], rank[u] + 1);
    }
}

struct Arc {
    int to, back;
    int capacity, gap;
};

// The sum of edge spans equals -sum(balance[u] * rank[u]). At optimality
// a flow from surplus to deficit balances can use only tight inequalities.
// Arcs of positive flow stay tight because both residual directions exist.
class TightFlow {
    const int anchor, source, sink, limit;
    std::vector<int>& rank;
    std::vector<std::vector<Arc>> network;
    std::vector<int> level, cursor, queue, path;
    int remaining = 0;

    void add(int u, int v, int capacity, int gap) {
        const int a = static_cast<int>(network[u].size());
        const int b = static_cast<int>(network[v].size());
        network[u].push_back({v, b, capacity, gap});
        network[v].push_back({u, a, 0, -gap});
    }

    int height(int v) const { return v == anchor ? 0 : rank[v]; }

    int slack(int u, const Arc& edge) const {
        // Arcs to or from the two flow terminals only impose capacities.
        if (u > anchor || edge.to > anchor) return 0;
        return height(edge.to) - height(u) - edge.gap;
    }

    bool layers() {
        std::fill(level.begin(), level.end(), -1);
        queue.clear();
        queue.push_back(source);
        level[source] = 0;
        for (std::size_t i = 0; i < queue.size(); ++i) {
            const int u = queue[i];
            if (level[sink] >= 0 && level[u] >= level[sink]) break;
            for (const auto& a : network[u]) {
                if (a.capacity && level[a.to] < 0 && !slack(u, a)) {
                    level[a.to] = level[u] + 1;
                    queue.push_back(a.to);
                }
            }
        }
        return level[sink] >= 0;
    }

    // Iterative Dinic search, including for chains thousands of layers deep.
    void block() {
        std::fill(cursor.begin(), cursor.end(), 0);
        path.clear();
        path.push_back(source);
        while (!path.empty()) {
            const int u = path.back();
            if (u == sink) {
                path.pop_back();
                int amount = remaining;
                for (int v : path) amount = std::min(amount, network[v][cursor[v]].capacity);
                for (int v : path) {
                    auto& a = network[v][cursor[v]];
                    a.capacity -= amount;
                    network[a.to][a.back].capacity += amount;
                }
                remaining -= amount;
                if (!remaining) return;
                path.resize(1);
                continue;
            }
            int& i = cursor[u];
            for (; i < static_cast<int>(network[u].size()); ++i) {
                const auto& a = network[u][i];
                if (a.capacity && level[a.to] == level[u] + 1 && !slack(u, a)) break;
            }
            if (i == static_cast<int>(network[u].size())) {
                level[u] = -1;
                path.pop_back();
            } else {
                path.push_back(network[u][i].to);
            }
        }
    }

    // S is the smallest source side of a minimum cut on tight arcs.
    // It is closed under tight constraints and has balance 'remaining'.
    // Shift S until another inequality becomes tight, retaining all flow.
    int shift() {
        if (level[anchor] >= 0) throw std::logic_error("rank anchor is movable");
        int step = limit + 1;
        for (int u : queue) {
            if (u == source) continue;
            for (const auto& a : network[u]) {
                if (a.capacity && level[a.to] < 0) step = std::min(step, slack(u, a));
            }
        }
        if (step < 1 || step > limit) throw std::logic_error("invalid rank shift");
        for (int u : queue) if (u != source) rank[u] += step;
        return step;
    }

public:
    TightFlow(const Rows& next, const std::vector<int>& balance, int depth,
              std::vector<int>& heights)
        : anchor(static_cast<int>(next.size())), source(anchor + 1), sink(anchor + 2),
          limit(depth), rank(heights), network(sink + 1), level(sink + 1), cursor(sink + 1) {
        for (int u = 0; u < anchor; ++u) {
            if (balance[u] > 0) {
                add(source, u, balance[u], 0);
                remaining += balance[u];
            } else if (balance[u] < 0) add(u, sink, -balance[u], 0);
        }
        const int unlimited = remaining + 1;
        for (int u = 0; u < anchor; ++u) {
            for (int v : next[u]) add(u, v, unlimited, 1);
            add(anchor, u, unlimited, 0);
            add(u, anchor, unlimited, -limit);
        }
    }

    std::uint64_t solve(int& shifts) {
        std::uint64_t saved = 0;
        while (remaining) {
            if (layers()) {
                block();
                continue;
            }
            if (++shifts > limit) throw std::logic_error("too many rank shifts");
            saved += static_cast<std::uint64_t>(remaining) * shift();
        }
        return saved;
    }
};

}  // namespace

Compaction compact_ranks(const Rows& next, const std::vector<int>& order, std::vector<int>& rank,
                         const std::vector<int>& weight) {
    Compaction info;
    info.initial_ranks = rank;
    info.routing_before = routing(next, rank);
    if (!info.routing_before) return info;
    const int limit = *std::max_element(rank.begin(), rank.end());
    std::vector<int> balance(rank.size());
    for (int u : order) {
        balance[u] += static_cast<int>(next[u].size());
        for (int v : next[u]) --balance[v];
    }
    warm_start(next, order, limit, balance, rank);
    for (int u : order) if (rank[u] != info.initial_ranks[u]) info.warm_components += weight[u];
    const auto warm_routing = routing(next, rank);
    std::uint64_t saved = 0;
    if (warm_routing) saved = TightFlow(next, balance, limit, rank).solve(info.shifts);
    info.routing_after = routing(next, rank);
    if (warm_routing > info.routing_before || info.routing_after + saved != warm_routing)
        throw std::logic_error("inconsistent rank compaction cost");
    for (int u : order) {
        if (rank[u] > limit || rank[u] < info.initial_ranks[u])
            throw std::logic_error("compacted layer out of range");
        if (rank[u] != info.initial_ranks[u]) info.moved_components += weight[u];
    }
    return info;
}

}  // namespace rankline
