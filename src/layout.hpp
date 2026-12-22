#pragma once

#include <cstddef>
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

namespace rankline {

using Edge = std::pair<int, int>;

struct Components {
    // The index of an SCC is the order of its smallest member.
    std::vector<std::vector<int>> components;
    std::vector<int> component_of;
};

// Iterative SCC discovery is also useful before routing. This avoids trying
// to expand very long edges which a graph reduction might remove entirely.
Components components(int node_count, const std::vector<Edge>& edges);

inline constexpr std::size_t default_exact_budget = 250000;
inline constexpr std::size_t maximum_exact_budget = 5000000;
inline constexpr int maximum_sift_radius = 24;
inline constexpr int maximum_sift_starts = 8;

struct Compaction {
    std::uint64_t routing_before = 0, routing_after = 0;
    int moved_components = 0, warm_components = 0, shifts = 0;
    std::vector<int> initial_ranks;  // Original depth for each SCC.
};

struct SiftRun {
    std::uint64_t crossings_before, crossings_after, trials, moves;
};

struct SiftStats {
    int radius = 0;
    int starts = 1, winner = 0;  // One-based, zero when skipped.
    std::vector<SiftRun> runs;   // Details only when multiple starts requested.
    std::uint64_t trials = 0, moves = 0, crossings_before = 0;
};

struct OrderingStats {
    std::size_t budget = default_exact_budget;
    std::size_t reserved = 0;
    std::size_t work = 0;
    int exact_runs = 0;
    int parts = 0;
    int sections = 0;
};

inline constexpr int exact_cycle_limit = 12;

struct CycleSpan {
    struct Entry {
        int component;
        std::uint64_t before, after;
        bool optimal;
    };
    std::uint64_t before = 0, after = 0;
    std::vector<Entry> components;
};

struct Layout : Components {
    Layout() = default;
    explicit Layout(Components scc) : Components(std::move(scc)) {}
    // Layers list actual nodes individually. Larger IDs are routing vertices.
    std::vector<std::vector<int>> layers;
    // Populated only for requested same-layer order constraints.
    std::vector<Edge> precedence;
    std::vector<std::vector<int>> layer_groups;  // Explicit same-layer sets, including SCC peers.
    std::vector<Edge> reused;  // Projected pairs before adding explicit rules.
    std::vector<std::vector<int>> initial_layers;
    // One route per input edge, with both real endpoints included.
    std::vector<std::vector<int>> paths;
    std::uint64_t crossings_before = 0;
    std::uint64_t crossings_after = 0;
    // Minimum proven for these ranks, blocks and fixed SCC member orders.
    bool optimal = false;
    OrderingStats search;
    SiftStats sifting;
    std::optional<Compaction> compaction;
    std::optional<CycleSpan> cycle_span;
};

// Requires 1..10000 real nodes, sorted unique edges (at most 50000),
// 0..24 passes and a sift radius of 0..24. Radius zero disables insertion.
// A positive radius supports 1..8 starts. Real IDs are dense integers in [0, node_count).
Layout layout(int node_count, const std::vector<Edge>& edges, int passes,
              std::size_t budget = default_exact_budget, const std::vector<Edge>& before = {},
              const std::vector<std::vector<int>>& saved = {}, int sift_radius = 0,
              bool compact = false, const std::vector<Edge>& same_layer = {}, int sift_starts = 1,
              bool shorten_cycles = false);

}  // namespace rankline
