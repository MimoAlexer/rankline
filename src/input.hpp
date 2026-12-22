#pragma once

#include "graph.hpp"

#include <map>
#include <string_view>

namespace rankline::input {

// All syntaxes share one bounded graph builder. An empty text field means
// implicit nodes and unlabeled edges. Canonical order is independent of input.
class Builder {
    struct Declaration {
        std::string text;
        bool declared = false;
        int index = -1;
    };
    std::map<std::string, Declaration> nodes;
    std::map<std::pair<std::string, std::string>, std::string> edges;
    std::size_t expanded = 0;

    Declaration& ensure(const std::string& id);
    void charge(std::size_t bytes);

public:
    std::string title;
    Direction direction = Direction::tb;

    void node(const std::string& id, std::string label = {}, bool strict = false);
    void edge(const std::string& from, const std::string& to, const std::string& label);
    Graph finish();
};

Graph dot(std::string_view source);
Graph json_graph(std::string_view source);
Graph csv_graph(std::string_view source);

}  // namespace rankline::input
