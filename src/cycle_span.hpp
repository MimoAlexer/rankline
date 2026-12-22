#pragma once

#include "layout.hpp"

namespace rankline {

// Components come from components(). Keep SCC indices and memberships
// unchanged and update the visible order inside each nontrivial SCC.
CycleSpan compact_cycles(Components& groups, const std::vector<Edge>& edges,
                         const std::vector<Edge>& before);

}  // namespace rankline
