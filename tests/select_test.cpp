#include "select.hpp"

#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace rankline;
using std::string;
using Arcs = std::vector<string>;

void check(bool ok, const string& reason) {
    if (!ok) throw std::runtime_error(reason);
}

const Arcs all{"AB", "AC", "BB", "BC", "BD", "CB", "CD", "CE",
               "DA", "DD", "DF", "ED", "FC", "ZZ"};

string label(const string& arc) {
    return arc == "BD" ? "" : arc + " & more";
}

Graph sample() {
    Graph graph;
    graph.title = "Routes & loops";
    graph.direction = Direction::rl;
    for (char c : string("ABCDEFZ")) graph.nodes.push_back({string(1, c), string("Node ") + c});
    for (const auto& arc : all) {
        auto id = [](char c) { return c == 'Z' ? 6 : c - 'A'; };
        graph.edges.emplace_back(id(arc[0]), id(arc[1]));
        graph.edge_labels.push_back(label(arc));
    }
    return graph;
}

void expect(const Graph& graph, const string& ids, const Arcs& arcs) {
    check(graph.title == "Routes & loops" && graph.direction == Direction::rl,
          "graph properties lost");
    string actual;
    for (const auto& node : graph.nodes) {
        actual += node.id;
        check(node.label == "Node " + node.id, "node label lost");
    }
    check(actual == ids, "expected " + ids + " but got " + actual);
    check(graph.edges.size() == arcs.size() && graph.edge_labels.size() == arcs.size(),
          "wrong edge or label count");
    for (std::size_t i = 0; i < arcs.size(); ++i) {
        auto [u, v] = graph.edges[i];
        check(graph.nodes.at(u).id + graph.nodes.at(v).id == arcs[i], "missing arc " + arcs[i]);
        check(graph.edge_labels[i] == label(arcs[i]), "wrong label for " + arcs[i]);
    }
}

Graph run(Selection& s) {
    auto graph = sample();
    select(graph, s);
    check(s.original_nodes == 7 && s.original_edges == 14, "wrong original size");
    return graph;
}

void test_focus() {
    auto graph = sample();
    Selection s;
    select(graph, s);
    expect(graph, "ABCDEFZ", all);
    check(s.original_nodes == 0 && s.original_edges == 0, "mode all changed metadata");

    s.mode = Mode::focus;
    s.start = "B";
    s.hops = 0;
    expect(run(s), "B", {"BB"});
    s.hops = 1;
    expect(run(s), "ABCD", {"AB", "AC", "BB", "BC", "BD", "CB", "CD", "DA", "DD"});
    s.walk = Walk::out;
    expect(run(s), "BCD", {"BB", "BC", "BD", "CB", "CD", "DD"});
    s.walk = Walk::in;
    expect(run(s), "ABC", {"AB", "AC", "BB", "BC", "CB"});
    s.hops = 2;
    expect(run(s), "ABCDF", {"AB", "AC", "BB", "BC", "BD", "CB", "CD", "DA", "DD", "DF", "FC"});
    s.start = "Z";
    s.hops = 9999;
    expect(run(s), "Z", {"ZZ"});
    check(s.distance == -1 && s.shortest_paths.empty(), "focus reported a route");
}

void test_route() {
    Selection s;
    s.mode = Mode::route;
    s.start = "A";
    s.target = "F";
    // Keep both arms and the common suffix. Discard loops, the BC/CB
    // cross-links, backward edges and the longer alternative through E.
    expect(run(s), "ABCDF", {"AB", "AC", "BD", "CD", "DF"});
    check(s.distance == 3 && s.shortest_paths == "2", "tied alternatives");
    s.start = "F";
    s.target = "A";
    expect(run(s), "ACDF", {"CD", "DA", "FC"});
    check(s.distance == 3 && s.shortest_paths == "1", "reverse route");
    s.start = s.target = "B";
    expect(run(s), "B", {});
    check(s.distance == 0 && s.shortest_paths == "1", "empty path");
}

void test_errors() {
    auto rejected = [](Mode mode, string start, string target, const string& reason) {
        auto graph = sample();
        Selection s;
        s.mode = mode;
        s.start = start;
        s.target = target;
        try {
            select(graph, s);
        } catch (const std::runtime_error& error) {
            check(string(error.what()).find(reason) != string::npos, "missing diagnostic " + reason);
            expect(graph, "ABCDEFZ", all);
            return;
        }
        throw std::runtime_error("expected error " + reason);
    };
    rejected(Mode::focus, "a", "", "unknown node ID 'a'");
    rejected(Mode::route, "missing", "A", "missing");
    rejected(Mode::route, "A", "middle", "middle");
    rejected(Mode::route, "A", "Z", "no directed path");
}

// Complete connections between consecutive rows produce width^levels paths.
// A single back edge checks that counting terminates on long cycles.
void layered(int width, int levels, const string& expected) {
    Graph graph;
    int target = 1 + width * levels;
    for (int i = 0; i <= target; ++i) {
        string id = "server " + std::to_string(10000 + i);
        graph.nodes.push_back({id, "same label"});
    }
    for (int u = 0; u < target; ++u) {
        int next = u == 0 ? 1 : 1 + width * ((u - 1) / width + 1);
        int count = next == target ? 1 : width;
        for (int j = 0; j < count; ++j) graph.edges.emplace_back(u, next + j);
    }
    graph.edges.emplace_back(target, 0);
    graph.edge_labels.resize(graph.edges.size());
    Selection s;
    s.mode = Mode::route;
    s.start = graph.nodes.front().id;
    s.target = graph.nodes.back().id;
    select(graph, s);
    check(s.distance == levels + 1 && s.shortest_paths == expected, "wrong layered path count");
    check(static_cast<int>(graph.nodes.size()) == s.original_nodes &&
          static_cast<int>(graph.edges.size()) == s.original_edges - 1,
          "wrong layered subgraph");
}

}  // namespace

int main() {
    try {
        test_focus();
        test_route();
        test_errors();
        layered(2, 100, "1267650600228229401496703205376");
        layered(10, 50, "1" + string(50, '0'));
        layered(1, 9998, "1");
        std::cout << "Graph selection tests passed\n";
    } catch (const std::exception& error) {
        std::cerr << "Selection test failed: " << error.what() << '\n';
        return 1;
    }
}
