#include "input.hpp"
#include "render.hpp"

#include <array>
#include <ostream>
#include <stdexcept>

namespace rankline {
namespace {

using std::string;
using std::string_view;
using std::runtime_error;

enum Column { kind, from, to, label, direction, column_count };
using Fields = std::array<string, column_count>;

Column column(const string& field) {
    if (field == "kind") return kind;
    if (field == "from" || field == "source") return from;
    if (field == "to" || field == "target") return to;
    if (field == "label") return label;
    if (field == "direction") return direction;
    throw runtime_error("unknown CSV column");
}

// The input reader validates UTF-8, bounds total bytes and normalizes
// physical line endings. Here only newlines outside quotes end a record.
class CsvReader {
    string_view text;
    std::size_t pos = 0, line = 1, record_line = 1;
    std::array<Column, column_count> columns{};
    std::size_t width = 0;
    bool explicit_kind = false, has_graph = false;
    input::Builder graph;

    bool next_record() {
        while (pos < text.size() && text[pos] == '\n') {
            ++line;
            ++pos;
        }
        record_line = line;
        return pos < text.size();
    }

    string field() {
        string value;
        bool quoted = pos < text.size() && text[pos] == '"';
        if (quoted) ++pos;
        int lines = 1;
        while (pos < text.size()) {
            char c = text[pos];
            if (!quoted && (c == ',' || c == '\n')) break;
            ++pos;
            if (c == '"') {
                if (!quoted) throw runtime_error("quote inside unquoted field");
                if (pos == text.size() || text[pos] != '"') {
                    if (pos < text.size() && text[pos] != ',' && text[pos] != '\n')
                        throw runtime_error("unexpected text after closing quote");
                    return value;
                }
                ++pos;  // Double quote inside a quoted field.
            } else if (c == '\n') {
                ++line;
                if (++lines > 32) throw runtime_error("field exceeds 32 lines");
            }
            value += c;
            if (value.size() > 2048) throw runtime_error("field exceeds 2048 bytes");
        }
        if (quoted) throw runtime_error("unterminated quoted field");
        return value;
    }

    bool comma() {
        if (pos == text.size()) return false;
        if (text[pos++] == ',') return true;
        ++line;
        return false;
    }

    void header() {
        if (!next_record()) throw runtime_error("missing header");
        std::array<bool, column_count> seen{};
        do {
            const auto key = column(field());
            if (seen[key]) throw runtime_error("duplicate CSV column");
            seen[key] = true;
            columns[width++] = key;
        } while (comma());
        if (!seen[from] || !seen[to]) throw runtime_error("expected from and to columns");
        explicit_kind = seen[kind];
    }

    void record() {
        Fields row;
        std::size_t n = 0;
        do {
            if (n == width) throw runtime_error("too many fields");
            row[columns[n++]] = field();
        } while (comma());
        if (n != width) throw runtime_error("too few fields");
        if (!explicit_kind) row[kind] = "edge";
        if (row[kind] == "graph") {
            if (has_graph) throw runtime_error("duplicate graph row");
            if (!row[from].empty() || !row[to].empty())
                throw runtime_error("graph row must have empty endpoints");
            has_graph = true;
            graph.title = std::move(row[label]);
            if (!row[direction].empty()) {
                const auto d = parse_direction(row[direction]);
                if (!d) throw runtime_error("direction needs tb, bt, lr, rl or auto");
                graph.direction = *d;
            }
            return;
        }
        if (!row[direction].empty()) throw runtime_error("direction belongs on the graph row");
        if (row[kind] == "node") {
            if (row[from].empty() || !row[to].empty()) throw runtime_error("node requires from and empty to");
            graph.node(row[from], std::move(row[label]), true);
        } else if (row[kind] == "edge") {
            if (row[from].empty() || row[to].empty()) throw runtime_error("edge requires from and to");
            graph.edge(row[from], row[to], row[label]);
        } else {
            throw runtime_error("kind needs graph, node or edge");
        }
    }

public:
    explicit CsvReader(string_view source) : text(source) {}

    Graph parse() {
        try {
            header();
            while (next_record()) record();
            return graph.finish();
        } catch (const runtime_error& e) {
            throw runtime_error("CSV line " + std::to_string(record_line) + ": " + e.what());
        }
    }
};

void csv_field(std::ostream& out, string_view field) {
    if (field.find_first_of(",\"\n\r\t") == string_view::npos &&
        (field.empty() || (field.front() != ' ' && field.back() != ' '))) {
        out << field;
        return;
    }
    out << '"';
    for (char c : field) {
        if (c == '"') out << '"';
        out << c;
    }
    out << '"';
}

}  // namespace

Graph input::csv_graph(string_view source) {
    return CsvReader(source).parse();
}

void write_csv(std::ostream& out, const Graph& graph, Direction direction) {
    out << "kind,from,to,label,direction\ngraph,,,";
    csv_field(out, graph.title);
    out << ',' << name(direction) << '\n';
    for (const auto& node : graph.nodes) {
        out << "node,";
        csv_field(out, node.id);
        out << ",,";
        csv_field(out, node.label);
        out << ",\n";
    }
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        auto [u, v] = graph.edges[e];
        out << "edge,";
        csv_field(out, graph.nodes[u].id);
        out << ',';
        csv_field(out, graph.nodes[v].id);
        out << ',';
        csv_field(out, graph.edge_labels[e]);
        out << ",\n";
    }
}

}  // namespace rankline
