#pragma once

#include "crossing.hpp"
#include "graph.hpp"
#include "legibility.hpp"

#include <optional>

namespace rankline {

struct Cycle {
    int component;
    std::vector<int> witness;
};

// One closed walk per cyclic SCC, including loops. Start at the smallest
// member, minimize hop count, then break ties by the vertex sequence.
std::vector<Cycle> cycles(const Graph& graph, const Components& groups);

// These limits concern the relation between the two computed layouts.
// Neither panel alone can fail a movement check.
struct MovementChecks {
    std::optional<std::uint64_t> max_reversed_pairs;
    std::optional<std::uint64_t> max_layer_moves;
    bool passed = true;
};

struct CrossingPeak {
    int index = -1;  // No witness when the maximum is zero.
    std::uint64_t count = 0;
};

struct CrossingPeaks {
    CrossingPeak edge, boundary;
};

// Largest final counts on a complete path and an adjacent-layer boundary.
// Ties favor the first index so a failing diagnosis is reproducible.
CrossingPeaks crossing_peaks(const CrossingDetails& details);

struct Checks {
    bool enabled = false;
    bool unchanged_required = false;
    bool acyclic_required = false;
    bool optimal_required = false;
    std::optional<int> min_label_px;
    std::optional<LabelSize> label_size;
    std::optional<std::uint64_t> max_crossings;
    std::optional<std::uint64_t> max_edge_crossings;
    std::optional<std::uint64_t> max_boundary_crossings;
    CrossingPeaks peaks;
    bool needs_peaks() const { return max_edge_crossings || max_boundary_crossings; }
    std::optional<std::uint64_t> max_route_cost;
    std::optional<std::uint64_t> min_disjoint;
    std::optional<std::uint64_t> min_node_disjoint;
    std::vector<Cycle> found;
    bool passed = true;
};

}  // namespace rankline
