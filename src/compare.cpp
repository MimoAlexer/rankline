#include "compare.hpp"

#include <utility>

namespace rankline {

const char* name(Change change) {
    switch (change) {
        case Change::added: return "added";
        case Change::removed: return "removed";
        case Change::relabeled: return "relabeled";
        case Change::same: return "unchanged";
    }
    return "unchanged";
}

Change Edit::change() const {
    if (!before) return Change::added;
    if (!after) return Change::removed;
    return Change::relabeled;
}

bool Comparison::metadata_changed() const {
    return before.title != after.title || before.direction != after.direction;
}

bool Comparison::equal() const {
    return nodes.empty() && edges.empty() && !metadata_changed();
}

namespace {

Revision revision(const Graph& graph) {
    return {graph.title, graph.direction, graph.nodes.size(), graph.edges.size()};
}

using Key = std::pair<std::string_view, std::string_view>;

Key key(const Graph& graph, bool edge, std::size_t i) {
    if (!edge) return {graph.nodes[i].id, {}};
    const auto [a, b] = graph.edges[i];
    return {graph.nodes[a].id, graph.nodes[b].id};
}

const std::string& label(const Graph& graph, bool edge, std::size_t i) {
    return edge ? graph.edge_labels[i] : graph.nodes[i].label;
}

// Canonical order in each graph is also lexicographic order by external
// endpoint IDs. Inserting an early ID renumbers nodes but requires no remap.
void merge(const Graph& base, const Graph& current, View view, bool edge,
           std::vector<Edit>& edits, std::vector<Change>& state) {
    const auto old_size = edge ? base.edges.size() : base.nodes.size();
    const auto new_size = edge ? current.edges.size() : current.nodes.size();
    state.assign(view == View::before ? old_size : new_size, Change::same);
    std::size_t i = 0, j = 0;
    while (i < old_size || j < new_size) {
        const auto left = i < old_size ? key(base, edge, i) : Key{};
        const auto right = j < new_size ? key(current, edge, j) : Key{};
        const bool take_left = j == new_size || (i < old_size && left <= right);
        const bool take_right = i == old_size || (j < new_size && right <= left);
        if (!take_left || !take_right || label(base, edge, i) != label(current, edge, j)) {
            auto& edit = edits.emplace_back();
            const auto& id = take_left ? left : right;
            edit.from = id.first;
            edit.to = id.second;
            if (take_left) edit.before = label(base, edge, i);
            if (take_right) edit.after = label(current, edge, j);
            if (view == View::before && take_left) state[i] = edit.change();
            if (view == View::after && take_right) state[j] = edit.change();
        }
        if (take_left) ++i;
        if (take_right) ++j;
    }
}

}  // namespace

Comparison compare(const Graph& base, const Graph& current, View view) {
    Comparison result;
    result.view = view;
    result.before = revision(base);
    result.after = revision(current);
    merge(base, current, view, false, result.nodes, result.node_state);
    merge(base, current, view, true, result.edges, result.edge_state);
    return result;
}

}  // namespace rankline
