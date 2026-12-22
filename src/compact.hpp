#pragma once

#include "layout.hpp"

namespace rankline {

// Rank the SCC DAG before allocating intermediate vertices. Each original
// inter-component edge has unit weight, including parallel component arcs.
Compaction compact_ranks(const std::vector<std::vector<int>>& next,
                         const std::vector<int>& order, std::vector<int>& rank,
                         const std::vector<int>& weight);

}  // namespace rankline
