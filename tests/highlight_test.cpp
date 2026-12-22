#include "highlight.hpp"

#include <array>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;
using Mask = std::vector<bool>;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

void link(Graph& graph, int from, int to) {
    graph.edges.emplace_back(from, to);
    graph.edge_labels.emplace_back("same");
}

int bit(int a, int b) { return 1 << (3 * a + b); }

Graph small(int nodes, int arcs) {
    const std::array<std::string, 3> ids{"007", "A B", "λ"};
    Graph graph;
    int index[3]{};
    for (int i = 0; i < 3; ++i) {
        if (!(nodes & (1 << i))) continue;
        index[i] = static_cast<int>(graph.nodes.size());
        graph.nodes.push_back({ids[i], "same"});
    }
    for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j)
        if (arcs & bit(i, j)) link(graph, index[i], index[j]);
    return graph;
}

void verify(const Overview& overview, const Graph& visible, int nodes, int arcs) {
    const auto& full = overview.original;
    auto marked = highlight(full, small(nodes, arcs));
    Mask expected_nodes, expected_edges;
    for (int i = 0; i < 3; ++i) expected_nodes.push_back(nodes & (1 << i));
    for (auto [a, b] : full.edges) expected_edges.push_back(arcs & bit(a, b));
    check(marked.nodes == expected_nodes && marked.paths == expected_edges, "directed projection");
    check(marked.original_nodes.empty() && marked.original_edges.empty(), "premature original masks");

    // Enumerate member pairs directly, independently of the production
    // component_of and edge-to-bundle path tables.
    const auto& groups = overview.groups.components;
    Mask boxes, bundles;
    for (const auto& members : groups) {
        bool hit = false;
        for (int v : members) if (nodes & (1 << v)) hit = true;
        boxes.push_back(hit);
    }
    for (auto [a, b] : visible.edges) {
        bool hit = false;
        for (int u : groups[a]) for (int v : groups[b])
            if (arcs & bit(u, v)) hit = true;
        bundles.push_back(hit);
    }
    collapse_highlight(marked, overview, visible);
    check(marked.nodes == boxes && marked.paths == bundles, "SCC or bundle projection");
    check(marked.original_nodes == expected_nodes && marked.original_edges == expected_edges,
          "lost original masks");
}

void exhaustive() {
    // Every directed graph on three vertices, including loops. For each
    // nonempty node subset, allow any subset of its available edges.
    int cases = 0;
    for (int edges = 0; edges < 512; ++edges) {
        auto visible = small(7, edges);
        const auto overview = collapse_cycles(visible);
        for (int nodes = 1; nodes < 8; ++nodes) {
            int allowed = 0;
            for (auto [a, b] : overview.original.edges)
                if ((nodes & (1 << a)) && (nodes & (1 << b))) allowed |= bit(a, b);
            for (int arcs = allowed; ; arcs = (arcs - 1) & allowed) {
                verify(overview, visible, nodes, arcs);
                ++cases;
                if (arcs == 0) break;
            }
        }
    }
    check(cases == 29763, "incomplete projection enumeration");
}

void shifted_ids() {
    Graph full, subset;
    for (auto id : {"A", "C", "E", "G"}) full.nodes.push_back({id, "same"});
    for (auto id : {"0", "B", "C", "D", "E", "H"}) subset.nodes.push_back({id, "other"});
    full.edges = {{0,1}, {1,2}, {2,1}, {2,2}, {3,0}};
    subset.edges = {{0,1}, {2,2}, {2,4}, {4,5}};
    full.edge_labels.resize(full.edges.size());
    subset.edge_labels.resize(subset.edges.size(), "other");
    const auto marked = highlight(full, subset);
    check(marked.nodes == Mask{false,true,true,false}, "shifted node identities");
    check(marked.paths == Mask{false,true,false,false,false}, "only C to E matches");
    const auto disjoint = highlight(full, small(7, 511));
    check(disjoint.nodes == Mask(4) && disjoint.paths == Mask(5), "disjoint IDs");
}

void large() {
    // The first five nodes form an SCC. Every other node has a five-link
    // bundle into it, but only one contributor in every fourth is marked.
    Graph full, subset;
    for (int i = 0; i < 10000; ++i) {
        full.nodes.push_back({std::to_string(10000 + i), "same"});
        for (int j = 0; j < 5; ++j) link(full, i, j);
        if (i % 2 == 1) subset.nodes.push_back(full.nodes.back());
        if (i % 4 == 3) link(subset, i / 2, 1);  // Target original node 3.
    }
    auto marked = highlight(full, subset);
    check(marked.nodes.size() == 10000 && marked.paths.size() == 50000, "full mask sizes");
    for (int i = 0; i < 10000; ++i) {
        check(marked.nodes[i] == (i % 2 == 1), "sparse node mask");
        for (int j = 0; j < 5; ++j)
            check(marked.paths[5*i+j] == (i % 4 == 3 && j == 3), "sparse path mask");
    }
    const auto overview = collapse_cycles(full);
    collapse_highlight(marked, overview, full);
    check(marked.nodes.size() == 9996 && marked.paths.size() == 9995, "bundle mask sizes");
    check(marked.nodes[0] && !marked.original_nodes[0] && marked.original_edges[18],
          "non-owner member and internal self-loop");
    for (int i = 5; i < 10000; ++i) {
        check(marked.nodes[i-4] == (i % 2 == 1), "visible singleton");
        check(marked.paths[i-5] == (i % 4 == 3), "one contributor marks an entire bundle");
    }
}

}  // namespace

int main() {
    exhaustive();
    shifted_ids();
    large();
    std::cout << "Highlight passed on 29763 subgraphs, shifted IDs and 50000 directed links\n";
}
