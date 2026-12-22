#pragma once

#include "graph.hpp"

#include <string>
#include <utility>
#include <vector>

namespace rankline {

struct Disjoint {
    std::vector<std::vector<std::string>> paths;
    std::vector<std::pair<std::string, std::string>> cut;
};

// A maximum set of link-disjoint optimal routes and an equally sized
// directed cut. Both lists are lexicographic. A zero-hop route has neither.
Disjoint link_disjoint(const Graph& route);

struct NodeDisjoint {
    std::vector<std::vector<std::string>> paths;
    std::vector<std::string> cut_nodes;
    bool direct_link = false;
};

// Only the two endpoints may be shared. Removing the cut nodes and the
// direct source-to-target link, when present, blocks every route.
NodeDisjoint node_disjoint(const Graph& route);

}  // namespace rankline
