#pragma once

#include "layout.hpp"

#include <functional>
#include <iosfwd>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace rankline {

enum class Direction { tb, bt, lr, rl, automatic };
enum class Format { rank, dot, json, csv, automatic };
const char* name(Format format);

std::optional<Direction> parse_direction(std::string_view text);
const char* name(Direction d);
bool bare_identifier(std::string_view id);

struct Node {
    std::string id;
    std::string label;
};

struct Graph {
    std::string title;
    Direction direction = Direction::tb;
    std::vector<Node> nodes;
    std::vector<Edge> edges;
    std::vector<std::string> edge_labels;  // Aligned with edges. Empty indicates no label.
};

// The optional hint is for a default Rank parse error only. Inspecting the
// first statement never changes the active grammar or reads more input.
Graph parse(std::istream& input, Format format = Format::rank, Format* resolved = nullptr,
            Format* hint = nullptr);

using OrderRule = std::function<void(const std::string&, const std::string&)>;
void read_order(std::istream& input, const OrderRule& add_pair, const OrderRule& same_layer = {});

// Chains contain only surviving node indices. Empty chains still account
// for original rows where no referenced node remains visible.
struct SavedOrder {
    std::vector<std::vector<int>> chains;
    std::vector<std::string> missing;
    std::size_t matched = 0;
    // Consecutive surviving indices of each equality group, sorted by pair.
    std::vector<Edge> layer_pairs;
};
SavedOrder read_saved_order(std::istream& input, const Graph& graph);

}  // namespace rankline
