#pragma once

#include "graph.hpp"

#include <cstdint>
#include <optional>

namespace rankline {

enum class Mode { all, focus, route, corridor, longest, changes };
enum class Walk { both, in, out };

// These indices belong to the graph at query time. A negative value means
// there is no distance or tight predecessor/successor in that direction.
struct CorridorNode {
    std::string id;
    std::int64_t from_start, to_target, extra;
    int previous, next;
    bool selected;
};

struct CorridorEdge {
    int from, to, cost;
    std::int64_t extra;
    bool selected;
};

struct CorridorAnalysis {
    std::vector<CorridorNode> nodes;
    std::vector<CorridorEdge> edges;
    std::int64_t next_detour = -1;
};

struct CorridorWitness {
    std::vector<int> walk;  // Indices into CorridorAnalysis::nodes, possibly repeated.
    std::int64_t cost = -1, extra = -1;
    bool selected = false;
};

// Query one node by ID, or pass two IDs for a directed link. Unreachable
// items have an empty walk. Items outside the detour may still be reachable.
CorridorWitness corridor_witness(const CorridorAnalysis& info, const std::string& from,
                                 const std::optional<std::string>& to = std::nullopt);

struct Selection {
    Mode mode = Mode::all;
    Walk walk = Walk::both;
    int hops = 1;
    std::string start, target;
    int original_nodes = 0, original_edges = 0;
    bool weighted = false;
    bool explain_corridor = false;
    std::optional<CorridorAnalysis> analysis;
    std::optional<CorridorWitness> witness;
    std::optional<std::uint64_t> detour;  // Corridor allowance above the shortest distance
    std::int64_t distance = -1;  // Cost for weighted routes, hops otherwise
    int min_hops = -1, max_hops = -1;  // Across all minimum-cost routes
    // Path counts are exact decimal integers even beyond 64 bits.
    std::string shortest_paths;
    std::string longest_paths;
    // Sorted change endpoints present in this revision, excluding any
    // unchanged node added solely to keep both drawings nonempty.
    std::vector<std::string> seeds;
    std::string anchor;
};

int node_index(const Graph& graph, const std::string& id);

// Restrict the graph before layout. The selection records the original size
// and, for a route or longest chain, its length and number of alternatives.
void select(Graph& graph, Selection& selection);

// Apply a single undirected neighborhood on the union of the two revisions.
// Metadata-only differences and unchanged inputs retain the full graphs.
void change_context(Graph& base, Selection& before, Graph& current, Selection& after, int hops);

}  // namespace rankline
