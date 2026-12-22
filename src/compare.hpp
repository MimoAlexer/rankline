#pragma once

#include "graph.hpp"

#include <optional>

namespace rankline {

enum class View { before, after, both };

enum class Change { same, added, removed, relabeled };
const char* name(Change change);

struct Revision {
    std::string title;
    Direction direction;
    std::size_t nodes, edges;
};

struct Edit {
    // A node has one ID (from) and an empty to. Empty labels are present
    // unlabeled edges. A null side means the object itself is absent.
    std::string from, to;
    std::optional<std::string> before, after;
    Change change() const;
};

struct Comparison {
    Revision before, after;
    View view = View::after;
    std::vector<Edit> nodes, edges;
    std::vector<Change> node_state, edge_state;  // Indexed in the displayed revision.
    int context_hops = -1;
    bool context_full = false;
    bool context_anchor = false;
    bool metadata_changed() const;
    bool equal() const;
    int header_height() const {
        return (view == View::before || metadata_changed() ? 74 : 52) + (context_hops >= 0 ? 22 : 0);
    }
};

// Compare sorted graph views by external ID, never by revision-local index.
Comparison compare(const Graph& base, const Graph& current, View view = View::after);

}  // namespace rankline
