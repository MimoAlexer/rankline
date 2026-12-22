#include "checks.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;

struct Candidate {
    unsigned required;
    std::vector<int> path;
};

using Choices = std::array<std::vector<Candidate>, 4>;

// A shortest closed walk through a specified root is a simple cycle. Enumerate
// every such cycle on four vertices, in increasing length then lexical order.
// Bit (4*u + v) records the directed edge u -> v, including diagonal loops.
Choices enumerate() {
    Choices choices;
    for (int length = 1; length <= 4; ++length) {
        std::array<int, 4> order{0, 1, 2, 3};
        do {
            auto& options = choices[order[0]];
            std::vector<int> path(order.begin(), order.begin() + length);
            path.push_back(order[0]);
            if (!options.empty() && options.back().path == path) continue;
            unsigned required = 0;
            for (int i = 0; i < length; ++i)
                required |= 1u << (4 * path[i] + path[i + 1]);
            options.push_back({required, path});
        } while (std::next_permutation(order.begin(), order.end()));
    }
    return choices;
}

std::vector<Cycle> reference(unsigned mask, const Choices& choices) {
    // Independent transitive closure determines the component roots.
    std::array<unsigned, 4> reach{};
    for (int u = 0; u < 4; ++u) reach[u] = ((mask >> (4 * u)) & 15u) | (1u << u);
    for (int k = 0; k < 4; ++k)
        for (auto& row : reach)
            if (row & (1u << k)) row |= reach[k];

    std::vector<Cycle> expected;
    int component = 0;
    for (int v = 0; v < 4; ++v) {
        bool root = true;
        for (int u = 0; u < v; ++u)
            if ((reach[u] & (1u << v)) && (reach[v] & (1u << u))) root = false;
        if (!root) continue;
        for (const auto& choice : choices[v]) {
            if ((mask & choice.required) == choice.required) {
                expected.push_back({component, choice.path});
                break;
            }
        }
        ++component;
    }
    return expected;
}

bool equal_cycles(const std::vector<Cycle>& a, const std::vector<Cycle>& b) {
    if (a.size() != b.size()) return false;
    for (std::size_t i = 0; i < a.size(); ++i)
        if (a[i].component != b[i].component || a[i].witness != b[i].witness) return false;
    return true;
}

Graph nodes(int n) {
    Graph graph;
    for (int i = 0; i < n; ++i) {
        auto id = "v" + std::to_string(10000 + i);
        graph.nodes.push_back({id, id});
    }
    return graph;
}

std::vector<Cycle> inspect(Graph& graph) {
    graph.edge_labels.resize(graph.edges.size());
    return cycles(graph, layout(static_cast<int>(graph.nodes.size()), graph.edges, 0));
}

void exhaustive() {
    const auto choices = enumerate();
    Graph graph = nodes(4);
    for (unsigned mask = 0; mask < (1u << 16); ++mask) {
        graph.edges.clear();
        for (int bit = 0; bit < 16; ++bit)
            if (mask & (1u << bit)) graph.edges.emplace_back(bit / 4, bit % 4);
        if (!equal_cycles(inspect(graph), reference(mask, choices)))
            throw std::runtime_error("incorrect cycle witnesses for mask " + std::to_string(mask));
    }
}

void tied_suffix() {
    // Reverse BFS encounters vertex 3 before vertex 2. The lexical tie breaks
    // at the second hop. The loop at 3 never passes through the required root.
    Graph graph = nodes(6);
    graph.edges = {{0, 1}, {1, 2}, {1, 3}, {2, 5}, {3, 3}, {3, 4}, {4, 0}, {5, 0}};
    graph.edge_labels.resize(graph.edges.size());
    auto result = layout(6, graph.edges, 0);
    std::vector<Cycle> expected{{0, {0, 1, 2, 5, 0}}};
    for (int pass = 0; pass < 2; ++pass) {
        if (!equal_cycles(cycles(graph, result), expected))
            throw std::runtime_error("cycle depends on traversal order");
        std::reverse(graph.edges.begin(), graph.edges.end());
    }
}

void stress() {
    constexpr int n = 10000;
    Graph graph = nodes(n);
    for (int i = 0; i < n; ++i) graph.edges.emplace_back(i, (i + 1) % n);
    const auto ring = inspect(graph);
    if (ring.size() != 1 || ring[0].witness.size() != n + 1)
        throw std::runtime_error("deep cycle length");
    for (int i = 0; i <= n; ++i)
        if (ring[0].witness[i] != i % n) throw std::runtime_error("deep cycle order");

    graph.edges.clear();
    std::vector<Cycle> expected;
    for (int i = 0; i < n; i += 2) {
        graph.edges.emplace_back(i, i + 1);
        graph.edges.emplace_back(i + 1, i);
        expected.push_back({i / 2, {i, i + 1, i}});
    }
    if (!equal_cycles(inspect(graph), expected))
        throw std::runtime_error("disconnected pairs");

    graph.edges.clear();
    expected.clear();
    for (int i = 0; i < n; i += 3) {
        graph.edges.emplace_back(i, i);
        expected.push_back({i, {i, i}});
    }
    if (!equal_cycles(inspect(graph), expected))
        throw std::runtime_error("skipped acyclic components");
}

}  // namespace

int main() {
    try {
        exhaustive();
        tied_suffix();
        stress();
        std::cout << "Cycle witnesses passed for 65536 four-node graphs and stress cases\n";
    } catch (const std::exception& error) {
        std::cerr << "Cycle test failed: " << error.what() << '\n';
        return 1;
    }
}
