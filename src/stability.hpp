#pragma once

#include "graph.hpp"

#include <optional>

namespace rankline {

struct LayerMove {
    std::string id;
    int before, after;
};

struct ReversedPair {
    std::string first, second;  // In the original drawing's order
    int before_layer, after_layer;
};

struct Stability {
    std::size_t shared_nodes = 0;
    std::vector<LayerMove> moved_layers;
    std::uint64_t comparable_pairs = 0;
    std::uint64_t inversions = 0;
    std::optional<ReversedPair> witness;
};

// Only real nodes that share a rank in each revision admit a meaningful
// comparison of their positions. A whole row can change ranks together.
Stability stability(const Graph& before, const Layout& old_layout,
                    const Graph& after, const Layout& new_layout);

// In-memory equivalent of exporting the old order and reusing it on the
// new graph, including missing IDs and chains that project to no nodes.
SavedOrder alignment(const Graph& before, const Layout& old_layout, const Graph& after);

}  // namespace rankline
