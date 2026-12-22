#include "select.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace rankline;
using Cost = std::int64_t;
using Costs = std::array<std::array<int, 4>, 4>;

std::string id(int vertex) { return std::string(1, char('A' + vertex)); }
std::string label(int n) { return n == 1 ? "" : n == 2 ? "002" : "3"; }

struct Answer {
    Cost cost = std::numeric_limits<Cost>::max();
    int min_hops = 9, max_hops = -1, paths = 0;
    bool keep[4]{};
    bool edges[4][4]{};

    // Enumerate every simple path directly. A positive-cost optimum never
    // needs a repeat, even when a self-loop exists at every vertex.
    void visit(const Costs& costs, int n, int goal, std::vector<int>& route, Cost value) {
        const int u = route.back();
        if (u == goal) {
            if (value > cost) return;
            if (value < cost) {
                *this = Answer{};
                cost = value;
            }
            ++paths;
            const int hops = static_cast<int>(route.size()) - 1;
            min_hops = std::min(min_hops, hops);
            max_hops = std::max(max_hops, hops);
            for (int v : route) keep[v] = true;
            for (int i = 0; i < hops; ++i) edges[route[i]][route[i+1]] = true;
            return;
        }
        for (int v = 0; v < n; ++v) {
            if (!costs[u][v] || std::find(route.begin(), route.end(), v) != route.end()) continue;
            route.push_back(v);
            visit(costs, n, goal, route, value + costs[u][v]);
            route.pop_back();
        }
    }
};

void exercise(Graph g, const Costs& costs, int n, int start, int target) {
    std::vector<int> route{start};
    Answer ref;
    ref.visit(costs, n, target, route, 0);
    Selection q;
    q.mode = Mode::route;
    q.weighted = true;
    q.start = id(start);
    q.target = id(target);
    try {
        select(g, q);
    } catch (const std::runtime_error& e) {
        if (!ref.paths && std::string(e.what()).find("no directed path") != std::string::npos) return;
        throw;
    }
    if (!ref.paths || q.distance != ref.cost || q.min_hops != ref.min_hops ||
        q.max_hops != ref.max_hops || q.shortest_paths != std::to_string(ref.paths))
        throw std::logic_error("cost, hop range, count or reachability mismatch");

    int index[4]{};
    std::size_t node = 0, edge = 0;
    for (int i = 0; i < n; ++i) {
        if (!ref.keep[i]) continue;
        if (g.nodes.at(node).id != id(i)) throw std::logic_error("projected vertex mismatch");
        index[i] = static_cast<int>(node++);
    }
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j < n; ++j) {
            if (!ref.edges[i][j]) continue;
            if (g.edges.at(edge) != Edge{index[i], index[j]} || g.edge_labels.at(edge) != label(costs[i][j]))
                throw std::logic_error("projected edge or label mismatch");
            ++edge;
        }
    }
    if (node != g.nodes.size() || edge != g.edges.size()) throw std::logic_error("unwanted route content");
}

}  // namespace

int main() {
    // Six candidate directed edges for each family. Each can be absent,
    // unlabelled (unit cost), labelled 002 or labelled 3.
    int queries = 0;
    for (int n : {3, 4}) {
        for (int code = 0; code < 4096; ++code) {
            Costs costs{};
            Graph graph;
            int state = code;
            for (int i = 0; i < n; ++i) {
                graph.nodes.push_back({id(i), id(i)});
                for (int j = 0; j < n; ++j) {
                    if (n == 4 && j <= i) continue;
                    if (i == j) costs[i][j] = 1;
                    else {
                        costs[i][j] = state % 4;
                        state /= 4;
                    }
                    if (costs[i][j]) {
                        graph.edges.emplace_back(i, j);
                        graph.edge_labels.push_back(label(costs[i][j]));
                    }
                }
            }
            for (int s = 0; s < n; ++s)
                for (int t = 0; t < n; ++t) {
                    exercise(graph, costs, n, s, t);
                    ++queries;
                }
        }
    }
    std::cout << "Weighted routes passed " << queries << " queries on 8192 graphs\n";
}
