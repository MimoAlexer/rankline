#include "reduce.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

Graph nodes(int n) {
    Graph g;
    g.title = "Build & deploy";
    g.direction = Direction::lr;
    for (int i = 0; i < n; ++i) {
        auto id = "v" + std::to_string(10000 + i);
        g.nodes.push_back({id, "label " + id});
    }
    return g;
}

void edge(Graph& graph, int u, int v, bool labeled) {
    graph.edges.emplace_back(u, v);
    graph.edge_labels.push_back(labeled ? std::to_string(u) + " → " + std::to_string(v) : "");
}

// Independent Floyd-Warshall oracle on the original vertices. A link crosses
// a redundant SCC boundary exactly when some vertex in a third component is
// reachable from the source and can itself reach the target.
struct Oracle {
    int n;
    std::array<std::array<bool, 8>, 8> path{};
    std::array<int, 8> group{};

    explicit Oracle(const Graph& g) : n(static_cast<int>(g.nodes.size())) {
        check(n <= 8, "oracle input too large");
        for (int u = 0; u < n; ++u) path[u][u] = true;
        for (auto [u, v] : g.edges) path.at(u).at(v) = true;
        for (int k = 0; k < n; ++k)
            for (int u = 0; u < n; ++u)
                for (int v = 0; v < n; ++v)
                    if (path[u][k] && path[k][v]) path[u][v] = true;
        int count = 0;
        for (int u = 0; u < n; ++u) {
            int root = 0;
            while (!path[u][root] || !path[root][u]) ++root;
            group[u] = root == u ? count++ : group[root];
        }
    }

    bool shortcut(int u, int v) const {
        if (group[u] == group[v]) return false;
        for (int w = 0; w < n; ++w) {
            if (group[w] != group[u] && group[w] != group[v] && path[u][w] && path[w][v])
                return true;
        }
        return false;
    }

    int first_hop(const Graph& reduced, int u, int v) const {
        int best = n;
        for (auto [a, b] : reduced.edges) {
            if (group[a] != group[u] || group[b] == group[u] || group[b] == group[v]) continue;
            if (path[b][v] && !shortcut(a, b)) best = std::min(best, group[b]);
        }
        check(best < n, "no essential outgoing link for removed edge");
        return best;
    }
};

void verify(const Graph& input, bool keep_labeled) {
    const Oracle original(input);
    auto g = input;
    auto result = reduce_transitive(g, keep_labeled);
    check(result.input_edges == static_cast<int>(input.edges.size()) &&
          result.keep_labeled == keep_labeled, "wrong reduction metadata");
    check(g.title == input.title && g.direction == input.direction &&
          g.nodes.size() == input.nodes.size(), "graph properties lost");
    for (std::size_t i = 0; i < g.nodes.size(); ++i)
        check(g.nodes[i].id == input.nodes[i].id && g.nodes[i].label == input.nodes[i].label,
              "node changed");
    const Oracle reduced(g);
    check(reduced.path == original.path, "reachability changed");

    int protected_count = 0;
    std::size_t kept = 0, removed = 0;
    for (std::size_t i = 0; i < input.edges.size(); ++i) {
        auto [u, v] = input.edges[i];
        const auto& label = input.edge_labels[i];
        const bool redundant = original.shortcut(u, v);
        if (redundant && !(keep_labeled && !label.empty())) {
            const auto& item = result.removed.at(removed++);
            check(item.from == u && item.to == v && item.label == label,
                  "wrong removed edge, order or label");
            check(item.via_component == reduced.first_hop(g, u, v),
                  "wrong first-hop component");
        } else {
            if (redundant) ++protected_count;
            check(g.edges.at(kept) == input.edges[i] && g.edge_labels.at(kept) == label,
                  "wrong retained edge, order or label");
            ++kept;
        }
    }
    check(kept == g.edges.size() && kept == g.edge_labels.size() &&
          removed == result.removed.size() && protected_count == result.retained_labeled,
          "wrong edge accounting");

    const auto once = g;
    auto twice = reduce_transitive(g, keep_labeled);
    check(twice.removed.empty() && twice.retained_labeled == protected_count &&
          g.edges == once.edges && g.edge_labels == once.edge_labels, "not idempotent");
}

void exhaustive() {
    auto graph = nodes(4);
    for (unsigned mask = 0; mask < (1u << 16); ++mask) {
        graph.edges.clear();
        graph.edge_labels.clear();
        for (int i = 0; i < 16; ++i) {
            if (mask & (1u << i)) edge(graph, i / 4, i % 4, (i + i / 4) % 2 == 0);
        }
        try {
            verify(graph, false);
            verify(graph, true);
        } catch (const std::exception& error) {
            throw std::runtime_error("four-node mask " + std::to_string(mask) + ": " + error.what());
        }
    }
}

void parallel_links() {
    // Components 0, 1 and 2 have interleaved IDs. There are two essential
    // first hops toward 3 (2 and 4). Protected shortcuts to 1 must never win.
    Graph graph = nodes(8);
    const int component[] = {0, 1, 2, 0, 1, 2, 3, 4};
    for (int u = 0; u < 8; ++u) {
        for (int v = 0; v < 8; ++v) {
            int a = component[u], b = component[v];
            if (a == b || a == 0 || (a == 2 && b == 1) || ((a == 1 || a == 4) && b == 3))
                edge(graph, u, v, (u + v) % 2 == 0);
        }
    }
    verify(graph, false);
    verify(graph, true);
}

void stress() {
    // The chain proves reachability of every shortcut without an all-pairs
    // test. Witnesses range across bitset word boundaries and long distances.
    constexpr int n = 10000;
    auto graph = nodes(n);
    for (int u = 0; u + 1 < n; ++u) {
        edge(graph, u, u + 1, true);
        if (u == 0)
            for (int v = 2; v <= 16; ++v) edge(graph, u, v, true);
        for (int v = std::max(n - 4, u + 2); v < n; ++v) edge(graph, u, v, false);
    }
    for (bool preserve : {false, true}) {
        auto reduced = graph;
        const auto result = reduce_transitive(reduced, preserve);
        const int pinned = preserve ? 15 : 0;
        check(result.input_edges == 50000 && result.retained_labeled == pinned,
              "large graph metadata");
        std::size_t kept = 0, removed = 0;
        for (std::size_t i = 0; i < graph.edges.size(); ++i) {
            auto [u, v] = graph.edges[i];
            if (v == u + 1 || (preserve && u == 0 && v <= 16)) {
                check(reduced.edges.at(kept) == graph.edges[i] &&
                      reduced.edge_labels.at(kept) == graph.edge_labels[i], "broken chain");
                ++kept;
            } else {
                const auto& item = result.removed.at(removed++);
                check(item.from == u && item.to == v && item.via_component == u + 1 &&
                      item.label == graph.edge_labels[i], "invalid large graph witness");
            }
        }
        check(kept == reduced.edges.size() && kept == reduced.edge_labels.size() &&
              removed == result.removed.size() && removed + pinned == 40001,
              "large graph edge accounting");
        auto again = reduce_transitive(reduced, preserve);
        check(again.removed.empty() && again.retained_labeled == pinned, "chain is not idempotent");
    }
}

}  // namespace

int main() {
    try {
        exhaustive();
        parallel_links();
        stress();
        std::cout << "Reduction passed for 65536 four-node graphs in both label modes, "
                     "parallel SCC links and 40001 shortcuts\n";
    } catch (const std::exception& error) {
        std::cerr << "Reduction test failed: " << error.what() << '\n';
        return 1;
    }
}
