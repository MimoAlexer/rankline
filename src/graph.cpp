#include "input.hpp"

#include <algorithm>
#include <istream>
#include <map>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace rankline {
namespace {

using std::runtime_error;
using std::string;
using std::string_view;

constexpr std::size_t max_bytes = 8 * 1024 * 1024;
constexpr std::size_t max_line = 65536;

bool first_char(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

bool identifier_char(char c) {
    return first_char(c) || (c >= '0' && c <= '9') || c == '.' || c == '-';
}

// Require XML-compatible UTF-8 and reject DEL and C1 control characters,
// including in comments. The JSON escape decoder checks the same scalars.
void validate(string_view line) {
    for (std::size_t i = 0; i < line.size();) {
        const auto invalid = [i] {
            return runtime_error("invalid UTF-8 or XML character at byte " + std::to_string(i + 1));
        };
        const auto lead = static_cast<unsigned char>(line[i++]);
        if (lead < 128) {
            if ((lead < 32 && lead != '\t') || lead == 0x7f) throw invalid();
            continue;
        }
        if (lead < 0xc2 || lead > 0xf4) throw invalid();
        const int extra = lead < 0xe0 ? 1 : (lead < 0xf0 ? 2 : 3);
        unsigned int scalar = lead & (0x3f >> extra);
        for (int j = 0; j < extra; ++j) {
            if (i >= line.size()) throw invalid();
            const auto next = static_cast<unsigned char>(line[i++]);
            if ((next & 0xc0) != 0x80) throw invalid();
            scalar = (scalar << 6) | (next & 0x3f);
        }
        if ((extra == 2 && scalar < 0x800) || (extra == 3 && scalar < 0x10000)
            || (scalar >= 0x80 && scalar <= 0x9f)
            || (scalar >= 0xd800 && scalar <= 0xdfff)
            || scalar == 0xfffe || scalar == 0xffff || scalar > 0x10ffff) {
            throw invalid();
        }
    }
}

struct Line {
    string_view s;
    std::size_t pos = 0;

    void skip() {
        while (pos < s.size() && (s[pos] == ' ' || s[pos] == '\t')) ++pos;
    }

    bool done() {
        skip();
        return pos == s.size() || s[pos] == '#';
    }

    bool arrow() const { return s.substr(pos, 2) == "->"; }

    [[noreturn]] void error(const string& what) const {
        throw runtime_error("byte " + std::to_string(pos + 1) + ": " + what);
    }

    string id(bool allow_quotes = true) {
        skip();
        if (allow_quotes && pos < s.size() && s[pos] == '"') return quoted();
        if (pos == s.size() || !first_char(s[pos])) error("expected an identifier");
        const auto begin = pos++;
        while (pos < s.size()) {
            const char c = s[pos];
            if (!identifier_char(c) || arrow()) break;
            ++pos;
        }
        if (pos - begin > 96) error("identifier exceeds 96 bytes");
        return string(s.substr(begin, pos - begin));
    }

    string quoted() {
        skip();
        if (pos == s.size() || s[pos] != '"') error("expected quoted text");
        ++pos;
        string result;
        int lines = 1;
        while (pos < s.size()) {
            char c = s[pos++];
            if (c == '"') {
                if (result.size() > 2048) error("text exceeds 2048 bytes");
                if (result.empty()) error("empty text");
                return result;
            }
            if (c == '\\') {
                if (pos == s.size()) error("incomplete escape");
                c = s[pos++];
                switch (c) {
                    case 'n': c = '\n'; break;
                    case 't': c = '\t'; break;
                    case '"': case '\\': break;
                    default: error("unsupported escape");
                }
            }
            if (c == '\n' && ++lines > 32) error("text exceeds 32 lines");
            result += c;
        }
        error("unterminated quoted text");
    }
};

struct Reader : input::Builder {
    bool has_direction = false;

    void statement(Line line) {
        if (line.done()) return;
        const bool quoted_head = line.s[line.pos] == '"';
        auto head = line.id();
        line.skip();
        if (line.arrow()) {
            do {
                line.pos += 2;
                auto next = line.id();
                line.skip();
                string label;
                if (line.pos < line.s.size() && line.s[line.pos] == '"') label = line.quoted();
                edge(head, next, label);
                head = std::move(next);
                if (line.done()) return;
            } while (line.arrow());
            line.error("expected '->' or end of line");
        } else if (quoted_head) {
            line.error("expected '->' after quoted ID");
        } else if (head == "direction") {
            if (has_direction) line.error("duplicate direction");
            const auto value = parse_direction(line.id(false));
            if (!value) line.error("direction needs tb, bt, lr, rl or auto");
            direction = *value;
            has_direction = true;
        } else if (head == "title") {
            if (!title.empty()) line.error("duplicate title");
            title = line.quoted();
        } else if (head == "node") {
            const string id = line.id();
            node(id, line.done() ? string{} : line.quoted(), true);
        } else {
            line.error("expected 'node', 'title', 'direction' or a directed edge (a -> b)");
        }
        if (!line.done()) line.error("unexpected text after statement");
    }
};

}  // namespace

namespace input {

Builder::Declaration& Builder::ensure(const string& id) {
    if (id.empty() || id.size() > 96 || id.find_first_of("\r\n\t") != string::npos) {
        throw runtime_error("node ID must be 1..96 bytes without line breaks or tabs");
    }
    auto& entry = nodes[id];
    if (nodes.size() > 10000) throw runtime_error("more than 10000 nodes");
    return entry;
}

void Builder::charge(std::size_t bytes) {
    expanded += bytes;
    if (expanded > max_bytes) throw runtime_error("expanded labels exceed 8 MiB");
}

void Builder::node(const string& id, string label, bool strict) {
    auto& entry = ensure(id);
    if (entry.declared && strict) throw runtime_error("duplicate node declaration for " + id);
    entry.declared = true;
    if (label.empty() || label == entry.text) return;
    if (!entry.text.empty()) throw runtime_error("conflicting labels for node " + id);
    charge(label.size());
    entry.text = std::move(label);
}

void Builder::edge(const string& from, const string& to, const string& label) {
    ensure(from);
    ensure(to);
    auto& text = edges[{from, to}];
    if (edges.size() > 50000) throw runtime_error("more than 50000 edges");
    if (label.empty() || label == text) return;
    if (!text.empty()) throw runtime_error("conflicting labels for edge " + from + " -> " + to);
    charge(label.size());
    text = label;
}

Graph Builder::finish() {
    if (nodes.empty()) throw runtime_error("empty graph: add a node or edge");
    Graph graph;
    graph.title = std::move(title);
    graph.direction = direction;
    graph.nodes.reserve(nodes.size());
    graph.edges.reserve(edges.size());
    graph.edge_labels.reserve(edges.size());
    for (auto& [id, decl] : nodes) {
        decl.index = static_cast<int>(graph.nodes.size());
        graph.nodes.push_back({id, decl.text.empty() ? id : std::move(decl.text)});
    }
    for (auto& [edge, label] : edges) {
        graph.edges.emplace_back(nodes.at(edge.first).index, nodes.at(edge.second).index);
        graph.edge_labels.push_back(std::move(label));
    }
    return graph;
}

}  // namespace input

bool bare_identifier(std::string_view id) {
    if (id.empty() || !first_char(id.front())) return false;
    for (const char c : id) if (!identifier_char(c)) return false;
    return true;
}

const char* name(Direction d) {
    switch (d) {
        case Direction::tb: return "tb";
        case Direction::bt: return "bt";
        case Direction::lr: return "lr";
        case Direction::rl: return "rl";
        case Direction::automatic: return "auto";
    }
    return "";
}

std::optional<Direction> parse_direction(std::string_view text) {
    for (auto d : {Direction::tb, Direction::bt, Direction::lr, Direction::rl, Direction::automatic})
        if (text == name(d)) return d;
    return std::nullopt;
}

const char* name(Format format) {
    switch (format) {
        case Format::rank: return "rank";
        case Format::dot: return "dot";
        case Format::json: return "json";
        case Format::csv: return "csv";
        case Format::automatic: return "auto";
    }
    throw std::logic_error("unknown input format");
}

// Reuse this test for an explicit auto probe and, on a Rank syntax
// error, a non-binding suggestion. The latter must never read ahead.
static Format classify(string_view head) {
    if (head.empty()) return Format::rank;
    if (head.front() == '{' || head.front() == '[') return Format::json;
    if (head.front() == '/') return Format::dot;
    // Rank statements can contain commas inside IDs, labels and comments.
    const auto comma = head.find(',');
    if (comma != string_view::npos) {
        auto field = head.substr(0, comma);
        if (field.size() >= 2 && field.front() == '"' && field.back() == '"')
            field = field.substr(1, field.size() - 2);
        for (const auto known : {"from", "to", "source", "target", "label", "kind", "direction"})
            if (field == known) return Format::csv;
    }
    // "digraph" and "strict" are valid Rank IDs. They may be immediately
    // followed by an arrow or may form the prefix of a longer identifier.
    for (string_view keyword : {"digraph", "strict"}) {
        if (head.size() < keyword.size()) continue;
        const auto same = [](char lower, char actual) {
            return lower == actual || (actual >= 'A' && actual <= 'Z' && actual - 'A' + 'a' == lower);
        };
        if (!std::equal(keyword.begin(), keyword.end(), head.begin(), same)) continue;
        // DOT allows a numeric graph name glued to the keyword, as in
        // digraph-.5{a}. Check for a complete Rank left-hand side first.
        Line candidate{head, keyword.size()};
        if (candidate.pos < head.size()) {
            const char c = head[candidate.pos];
            if (first_char(c) || (c >= '0' && c <= '9')) return Format::rank;
        }
        while (candidate.pos < head.size() && identifier_char(head[candidate.pos])
               && !candidate.arrow()) ++candidate.pos;
        candidate.skip();
        if (candidate.arrow()) return Format::rank;
        return Format::dot;
    }
    return Format::rank;
}

// Probe a bounded prefix without requiring a seek. The chosen reader sees
// the same bytes, including the BOM, comments and original line endings.
static Format probe(std::istream& input, string& prefix) {
    const auto read = [&]() {
        const auto c = input.get();
        if (c != std::char_traits<char>::eof()) {
            if (prefix.size() == max_bytes) throw runtime_error("input exceeds 8 MiB");
            prefix.push_back(static_cast<char>(c));
        }
        return c;
    };
    const auto eof = std::char_traits<char>::eof();
    int c = read();
    if (c == 0xef) {
        if (read() != 0xbb || read() != 0xbf) return Format::rank;
        c = read();
    }
    for (;;) {
        while (c == ' ' || c == '\t' || c == '\r' || c == '\n') c = read();
        if (c != '#') break;
        while (c != eof && c != '\n') c = read();
    }
    if (c == eof) return Format::rank;
    const std::size_t begin = prefix.size() - 1;
    if (c != '{' && c != '[' && c != '/') {
        while (c != eof && c != ',' && c != '\n' && c != '\r'
               && prefix.size() - begin <= max_line) c = read();
    }
    return classify(string_view(prefix).substr(begin));
}

template <typename Consumer>
static void checked_lines(std::istream& input, Format format, Consumer&& process, string_view prefix = {}) {
    string line;
    std::size_t bytes = 0, number = 1;
    const auto consume = [&] {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (number == 1 && line.compare(0, 3, "\xef\xbb\xbf") == 0) line.erase(0, 3);
        validate(line);
        process(line);
        line.clear();
        ++number;
    };
    try {
        char c;
        bool previous_cr = false;
        const auto accept = [&](char c) {
            if (++bytes > max_bytes) throw runtime_error("input exceeds 8 MiB");
            if (format == Format::json || format == Format::csv) {
                if (previous_cr && c == '\n') {
                    previous_cr = false;
                    return;
                }
                previous_cr = c == '\r';
                if (previous_cr) c = '\n';
            }
            if (c == '\n') consume();
            else if (format != Format::json && line.size() == max_line) throw runtime_error("line exceeds 65536 bytes");
            else line += c;
        };
        for (char byte : prefix) accept(byte);
        while (input.get(c)) accept(c);
        if (input.bad() || !input.eof()) throw runtime_error("error reading input");
        if (!line.empty()) consume();
    } catch (const runtime_error& e) {
        throw runtime_error("line " + std::to_string(number) + ": " + e.what());
    }
}

void read_order(std::istream& input, const OrderRule& add_pair, const OrderRule& same_layer) {
    std::size_t pairs = 0;
    checked_lines(input, Format::rank, [&](string_view source) {
        Line line{source};
        if (line.done()) return;
        const auto identifier = [&] {
            auto id = line.id();
            if (id.size() > 96 || id.find_first_of("\r\n\t") != string::npos)
                line.error("node ID must be 1..96 bytes without line breaks or tabs");
            return id;
        };
        auto left = identifier();
        char op = 0;
        do {
            line.skip();
            if (line.pos == source.size() || (source[line.pos] != '<' && source[line.pos] != '='))
                line.error("expected '<' between node IDs or '=' for a shared layer");
            if (op && op != source[line.pos]) line.error("cannot mix '<' and '=' on one line");
            op = source[line.pos++];
            auto right = identifier();
            if (++pairs > 50000) line.error("more than 50000 order pairs");
            if (op == '<') {
                add_pair(left, right);
            } else {
                if (left == right) line.error("'=' requires two distinct node IDs");
                if (!same_layer) line.error("same-layer rules are not supported here");
                same_layer(left, right);
            }
            left = std::move(right);
        } while (!line.done());
    });
}

SavedOrder read_saved_order(std::istream& input, const Graph& graph) {
    // Map entries have stable addresses. A saved ID can belong to both
    // an ordered chain and a separate equivalence class of layer peers.
    struct Link {
        Link* previous = nullptr;
        Link* next = nullptr;
        int visible = -1;
        Link* parent = nullptr;
        int size = 1, last = -1;
    };
    std::map<string, Link> links;
    const auto entry = [&](const string& id) {
        auto* link = &links[id];
        if (links.size() > 10000) throw runtime_error("more than 10000 saved node IDs");
        return link;
    };
    const auto root = [](Link* link) {
        while (link->parent) {
            if (link->parent->parent) link->parent = link->parent->parent;
            link = link->parent;
        }
        return link;
    };
    const auto ordered = [&](const string& a, const string& b) {
        auto* left = entry(a);
        auto* right = entry(b);
        if ((left->next && left->next != right) || (right->previous && right->previous != left))
            throw runtime_error("--reuse-order needs disjoint chains. Use --order-file for branching rules");
        left->next = right;
        right->previous = left;
    };
    const auto peers = [&](const string& a, const string& b) {
        auto* left = root(entry(a));
        auto* right = root(entry(b));
        if (left == right) return;
        if (left->size < right->size) std::swap(left, right);
        right->parent = left;
        left->size += right->size;
    };
    read_order(input, ordered, peers);

    // Merge the sorted ID sets only after uniting every peer group. An
    // absent intermediate ID still connects visible nodes on either side.
    SavedOrder saved;
    std::size_t index = 0, chained = 0;
    for (auto& [id, link] : links) {
        if (link.previous || link.next) ++chained;
        while (index < graph.nodes.size() && graph.nodes[index].id < id) ++index;
        if (index < graph.nodes.size() && graph.nodes[index].id == id) {
            link.visible = static_cast<int>(index);
            ++saved.matched;
            auto& last = root(&link)->last;
            if (last >= 0) saved.layer_pairs.emplace_back(last, link.visible);
            last = link.visible;
        } else {
            saved.missing.push_back(id);
        }
    }
    std::sort(saved.layer_pairs.begin(), saved.layer_pairs.end());
    std::size_t used = 0;
    for (const auto& [id, start] : links) {
        if (start.previous || !start.next) continue;
        auto& chain = saved.chains.emplace_back();
        for (auto* link = &start; link; link = link->next) {
            ++used;
            if (link->visible >= 0) chain.push_back(link->visible);
        }
    }
    // Count missing chain members as well, but ignore equality-only IDs.
    // Any chained vertex not reached from a head belongs to a cycle.
    if (used != chained) throw runtime_error("cycle in saved order");
    return saved;
}

Graph parse(std::istream& input, Format format, Format* resolved, Format* hint) {
    string prefix;
    if (format == Format::automatic) format = probe(input, prefix);
    if (resolved) *resolved = format;
    Reader b;
    string source;
    checked_lines(input, format, [&](const string& line) {
        if (format == Format::rank) {
            if (hint) {
                Line content{line};
                if (!content.done()) {
                    *hint = classify(content.s.substr(content.pos));
                    hint = nullptr;
                }
            }
            b.statement({line});
        } else {
            source += line;
            source += '\n';
        }
    }, prefix);
    if (format == Format::dot) return rankline::input::dot(source);
    if (format == Format::json) return rankline::input::json_graph(source);
    if (format == Format::csv) return rankline::input::csv_graph(source);
    return b.finish();
}

}  // namespace rankline
