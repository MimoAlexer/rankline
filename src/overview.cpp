#include "overview.hpp"

#include <algorithm>
#include <map>
#include <string_view>

namespace rankline {
namespace {

using std::string;

// Inputs have already passed UTF-8 validation. Never split a code point or
// let a multiline original label dominate the compact overview.
string preview(std::string_view text) {
    string result;
    bool space = false;
    int count = 0;
    for (std::size_t i = 0; i < text.size();) {
        const auto first = i++;
        while (i < text.size() && (static_cast<unsigned char>(text[i]) & 0xc0) == 0x80) ++i;
        if (text[first] == ' ' || text[first] == '\t' || text[first] == '\n' || text[first] == '\r') {
            space = !result.empty();
            continue;
        }
        if (count + (space ? 2 : 1) > 28) {
            result += "\u2026";
            break;
        }
        if (space) {
            result += ' ';
            ++count;
        }
        space = false;
        result.append(text, first, i - first);
        ++count;
    }
    return result;
}

string summary(const Graph& original, const std::vector<int>& members) {
    const auto n = members.size();
    string label = n == 1 ? "Self-loop" : "Cycle (" + std::to_string(n) + " nodes)";
    for (std::size_t i = 0; i < n && i < 3; ++i) {
        const auto& node = original.nodes[members[i]];
        auto line = preview(node.label);
        if (line.empty()) line = preview(node.id);
        label += "\n" + line;
    }
    if (n > 3) label += "\n+ " + std::to_string(n - 3) + " more";
    return label;
}

string bundle(const Graph& original, const std::vector<int>& edges) {
    const auto& first = original.edge_labels[edges.front()];
    if (edges.size() == 1) return first;
    string label = std::to_string(edges.size()) + " links";
    if (!first.empty() && std::all_of(edges.begin(), edges.end(), [&](int e) {
            return original.edge_labels[e] == first;
        })) {
        auto line = preview(first);
        if (!line.empty()) label += "\n" + line;
    }
    return label;
}

}  // namespace

Overview collapse_cycles(Graph& graph) {
    Overview overview;
    overview.original = std::move(graph);
    const auto& original = overview.original;
    overview.groups = components(static_cast<int>(original.nodes.size()), original.edges);
    const auto& groups = overview.groups;
    overview.cyclic.resize(groups.components.size());
    overview.path.assign(original.edges.size(), -1);
    std::map<Edge, std::vector<int>> links;
    for (std::size_t e = 0; e < original.edges.size(); ++e) {
        auto [u, v] = original.edges[e];
        int a = groups.component_of[u], b = groups.component_of[v];
        if (a == b) overview.cyclic[a] = true;
        else links[{a, b}].push_back(static_cast<int>(e));
    }

    // SCCs are already sorted by least member. Using that member's ID keeps
    // IDs unique and within input limits and makes original SCC indices usable
    // as visible node indices even when reduction and collapse are combined.
    graph = Graph{};
    graph.title = original.title;
    graph.direction = original.direction;
    graph.nodes.reserve(groups.components.size());
    for (std::size_t c = 0; c < groups.components.size(); ++c) {
        const auto& members = groups.components[c];
        const auto& first = original.nodes[members.front()];
        if (overview.cyclic[c]) {
            graph.nodes.push_back({first.id, summary(original, members)});
            ++overview.cycles;
        } else {
            graph.nodes.push_back(first);
        }
    }
    for (const auto& [link, indices] : links) {
        int path = static_cast<int>(graph.edges.size());
        for (auto e : indices) overview.path[e] = path;
        graph.edges.push_back(link);
        graph.edge_labels.push_back(bundle(original, indices));
    }
    return overview;
}

}  // namespace rankline
