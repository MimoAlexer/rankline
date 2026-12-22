#pragma once

#include "graph.hpp"

#include <cstddef>
#include <string>
#include <utility>
#include <vector>

namespace rankline {

struct RouteFacts {
    std::size_t query_nodes = 0, query_edges = 0;
    std::vector<std::string> required_nodes, branch_nodes;
    std::vector<std::pair<std::string, std::string>> required_edges;
};

// Input is the union of all optimal routes. Required items are in traversal
// order and branch nodes are in canonical ID order.
RouteFacts route_facts(const Graph& route);

}  // namespace rankline
