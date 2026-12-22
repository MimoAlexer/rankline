#include "input.hpp"

#include <algorithm>
#include <set>
#include <stdexcept>

namespace rankline::input {
namespace {

using std::string;
using std::string_view;
using std::runtime_error;

bool letter(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
        || c == '_' || static_cast<unsigned char>(c) >= 128;
}

bool digit(char c) { return c >= '0' && c <= '9'; }

string lower(string text) {
    for (auto& c : text) {
        if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
    }
    return text;
}

enum class Kind { bare, quoted, arrow, open, close, left, right, equal, separator, end };

struct Token {
    Kind kind;
    string text;
    int line;
};

// A deliberately small DOT dialect. Keep lookahead to one token and do not
// guess at semantics for ports, named subgraphs, markup or graph-wide defaults.
class Lexer {
    string_view source;
    std::size_t pos = 0;
    int line = 1;

    char peek(std::size_t n = 0) const {
        return pos + n < source.size() ? source[pos + n] : '\0';
    }

    char take() {
        char c = source[pos++];
        if (c == '\n') ++line;
        return c;
    }

    [[noreturn]] void fail(const string& message) const {
        throw runtime_error("DOT line " + std::to_string(line) + ": " + message);
    }

    void skip() {
        for (;;) {
            if (peek() == ' ' || peek() == '\t' || peek() == '\n') {
                take();
            } else if (peek() == '#' || (peek() == '/' && peek(1) == '/')) {
                while (peek() && peek() != '\n') take();
            } else if (peek() == '/' && peek(1) == '*') {
                pos += 2;
                while (peek() && !(peek() == '*' && peek(1) == '/')) take();
                if (!peek()) fail("unterminated block comment");
                pos += 2;
            } else {
                return;
            }
        }
    }

    string quoted() {
        string value;
        int lines = 1;
        while (peek()) {
            char c = take();
            if (c == '"') return value;
            if (c == '\\') {
                if (!peek()) break;
                c = take();
                if (c == '\n') continue; // DOT continued string
                if (c == 'n') c = '\n';
                else if (c == 't') c = '\t';
                else if (c != '\\' && c != '"') fail("unsupported string escape");
            }
            if (c == '\n' && ++lines > 32) fail("text exceeds 32 lines");
            value += c;
            if (value.size() > 2048) fail("text exceeds 2048 bytes");
        }
        fail("unterminated quoted string");
    }

public:
    explicit Lexer(string_view text) : source(text) {}

    Token next() {
        skip();
        const auto start = pos;
        const int number = line;
        if (!peek()) return {Kind::end, {}, number};
        const char c = take();
        switch (c) {
            case '"': return {Kind::quoted, quoted(), number};
            case '{': return {Kind::open, {}, number};
            case '}': return {Kind::close, {}, number};
            case '[': return {Kind::left, {}, number};
            case ']': return {Kind::right, {}, number};
            case '=': return {Kind::equal, {}, number};
            case ';': case ',': return {Kind::separator, {}, number};
            case '<': fail("HTML labels are unsupported. Use quoted text");
            case ':': fail("ports are unsupported");
            case '-':
                if (peek() == '>') {
                    take();
                    return {Kind::arrow, {}, number};
                }
                if (peek() == '-') fail("expected a directed edge (->)");
                break;
            default: break;
        }
        if (letter(c)) {
            while (letter(peek()) || digit(peek())) take();
        } else if (c == '.' || c == '-' || digit(c)) {
            pos = start;
            if (peek() == '-') take();
            bool any = digit(peek());
            while (digit(peek())) take();
            if (peek() == '.') {
                take();
                if (digit(peek())) any = true;
                while (digit(peek())) take();
            }
            if (!any || letter(peek()) || peek() == '.') fail("invalid numeric identifier");
        } else {
            fail("unsupported punctuation. Quote IDs containing spaces or symbols");
        }
        if (pos - start > 2048) fail("token exceeds 2048 bytes");
        return {Kind::bare, string(source.substr(start, pos - start)), number};
    }
};

enum class Scope { graph, node, edge, defaults };

class Parser {
    Lexer lexer;
    Token token;
    Builder graph;
    bool has_direction = false;
    std::size_t remaining_products = 1000000;

    [[noreturn]] void fail(const string& message) const {
        throw runtime_error("DOT line " + std::to_string(token.line) + ": " + message);
    }

    void advance() { token = lexer.next(); }

    bool eat(Kind expected) {
        if (token.kind != expected) return false;
        advance();
        return true;
    }

    bool keyword(string_view word) const {
        return token.kind == Kind::bare && lower(token.text) == word;
    }

    string value() {
        if (token.kind != Kind::quoted && token.kind != Kind::bare) fail("expected a value");
        auto result = std::move(token.text);
        advance();
        return result;
    }

    string id() {
        if (keyword("graph") || keyword("node") || keyword("edge") || keyword("subgraph")
            || keyword("digraph") || keyword("strict")) {
            fail("reserved keyword. Quote it as an ID");
        }
        return value();
    }

    void set_direction(const string& value) {
        auto key = lower(value);
        Direction d;
        if (key == "tb") d = Direction::tb;
        else if (key == "lr") d = Direction::lr;
        else if (key == "bt") d = Direction::bt;
        else if (key == "rl") d = Direction::rl;
        else fail("rankdir needs TB, LR, BT or RL");
        if (has_direction && graph.direction != d) fail("conflicting rankdir values");
        graph.direction = d;
        has_direction = true;
    }

    void attribute(Scope scope, const string& key, const string& text, string& label) {
        static constexpr string_view ignored[] = {
            "shape", "style", "color", "fontname", "fontsize", "fontcolor", "fillcolor",
            "bgcolor", "penwidth", "margin", "width", "height", "nodesep", "ranksep",
            "splines", "arrowsize", "labelloc", "labeljust", "tooltip"
        };
        if (std::find(std::begin(ignored), std::end(ignored), key) != std::end(ignored)) return;
        if (key == "rankdir" && scope == Scope::graph) return set_direction(text);
        if (key != "label") fail("unsupported attribute " + key);
        if (scope == Scope::defaults) fail("node and edge label defaults are unsupported");
        if (text.empty()) fail("empty text");
        auto& dest = scope == Scope::graph ? graph.title : label;
        if (!dest.empty() && dest != text) fail("conflicting labels");
        dest = text;
    }

    string attributes(Scope scope) {
        string label;
        while (eat(Kind::left)) {
            while (!eat(Kind::right)) {
                if (eat(Kind::separator)) continue;
                auto key = lower(value());
                if (!eat(Kind::equal)) fail("expected '=' after attribute name");
                attribute(scope, key, value(), label);
            }
        }
        return label;
    }

    using Members = std::set<string>;
    struct Endpoint {
        std::vector<string> ids;
        bool grouped = false;
    };

    bool starts_group() const {
        return keyword("subgraph") || token.kind == Kind::open;
    }

    Endpoint group(int depth) {
        if (depth >= 32) fail("anonymous groups exceed 32 levels");
        if (keyword("subgraph")) advance();
        if (!eat(Kind::open)) fail("named subgraphs are unsupported");
        Members members;
        while (!eat(Kind::close)) {
            if (token.kind == Kind::end) fail("expected '}' after group");
            if (!eat(Kind::separator)) statement(depth + 1, &members);
        }
        return {{members.begin(), members.end()}, true};
    }

    void statement(int depth = 0, Members* members = nullptr) {
        const int start = token.line;
        if (keyword("graph") || keyword("node") || keyword("edge")) {
            if (depth) fail("settings and defaults in groups are unsupported");
            auto scope = keyword("graph") ? Scope::graph : Scope::defaults;
            advance();
            if (token.kind != Kind::left) fail("expected an attribute list");
            attributes(scope);
            return;
        }
        Endpoint first;
        if (starts_group()) first = group(depth);
        else {
            auto head = id();
            if (eat(Kind::equal)) {
                if (depth) fail("settings in groups are unsupported");
                string unused;
                attribute(Scope::graph, lower(head), value(), unused);
                return;
            }
            first.ids.push_back(std::move(head));
        }

        // A group contributes all its members, including nodes that occur
        // only on internal links. Register singletons even next to an empty
        // group, where no edge will be created for that endpoint.
        std::vector<Endpoint> chain;
        const auto append = [&](Endpoint endpoint) {
            if (!endpoint.grouped) {
                try {
                    graph.node(endpoint.ids.front());
                } catch (const runtime_error& error) {
                    throw runtime_error("DOT line " + std::to_string(start) + ": " + error.what());
                }
            }
            if (members) members->insert(endpoint.ids.begin(), endpoint.ids.end());
            if (!chain.empty() && (chain.back().grouped || endpoint.grouped)) {
                // IDs were validated on first use and deduplicated within
                // groups, so both factors are at most the graph's node cap.
                const auto count = chain.back().ids.size() * endpoint.ids.size();
                if (count > remaining_products) fail("more than 1000000 grouped edge candidates");
                remaining_products -= count;
            }
            chain.push_back(std::move(endpoint));
        };
        append(std::move(first));
        while (eat(Kind::arrow)) {
            if (chain.size() > 50000) fail("edge chain exceeds 50000 hops");
            if (starts_group()) append(group(depth));
            else append({{id()}, false});
        }
        if (chain.size() == 1 && chain.front().grouped) {
            if (token.kind == Kind::left) fail("standalone groups cannot have attributes");
            return;
        }
        auto label = attributes(chain.size() == 1 ? Scope::node : Scope::edge);
        try {
            if (chain.size() == 1 && !label.empty())
                graph.node(chain.front().ids.front(), std::move(label));
            // Each adjacent product receives the outer label. Internal
            // statements were already parsed with their own attributes.
            for (std::size_t i = 1; i < chain.size(); ++i)
                for (const auto& from : chain[i - 1].ids)
                    for (const auto& to : chain[i].ids) graph.edge(from, to, label);
        } catch (const runtime_error& error) {
            throw runtime_error("DOT line " + std::to_string(start) + ": " + error.what());
        }
    }

public:
    explicit Parser(string_view text) : lexer(text), token(lexer.next()) {}

    Graph parse() {
        if (keyword("strict")) advance();
        if (!keyword("digraph")) fail("expected digraph");
        advance();
        if (token.kind != Kind::open) id(); // A graph name need not be a visible title.
        if (!eat(Kind::open)) fail("expected '{'");
        while (!eat(Kind::close)) {
            if (token.kind == Kind::end) fail("expected '}'");
            if (!eat(Kind::separator)) statement();
        }
        if (token.kind != Kind::end) fail("unexpected text after graph");
        return graph.finish();
    }
};

}  // namespace

Graph dot(string_view source) { return Parser(source).parse(); }

}  // namespace rankline::input
