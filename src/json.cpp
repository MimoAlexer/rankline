#include "input.hpp"

#include <set>
#include <stdexcept>

namespace rankline::input {
namespace {

using std::string;
using std::string_view;

// Parse only the graph schema. The call graph has fixed depth: an unexpected
// array/object is rejected immediately. No generic JSON tree is materialized.
class Reader {
    string_view text;
    std::size_t pos = 0;
    Builder graph;

    [[noreturn]] void fail(const string& message) const {
        throw std::runtime_error("JSON byte " + std::to_string(pos + 1) + ": " + message);
    }

    void space() {
        while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t'
               || text[pos] == '\n' || text[pos] == '\r')) ++pos;
    }

    bool at(char c) {
        space();
        return pos < text.size() && text[pos] == c;
    }

    bool eat(char c) {
        if (!at(c)) return false;
        ++pos;
        return true;
    }

    void expect(char c) {
        if (!eat(c)) fail(string("expected '") + c + "'");
    }

    unsigned unit() {
        unsigned value = 0;
        for (int j = 0; j < 4; ++j) {
            if (pos == text.size()) fail("incomplete Unicode escape");
            const char c = text[pos++];
            value *= 16;
            if (c >= '0' && c <= '9') value += c - '0';
            else if (c >= 'a' && c <= 'f') value += c - 'a' + 10;
            else if (c >= 'A' && c <= 'F') value += c - 'A' + 10;
            else fail("invalid Unicode escape");
        }
        return value;
    }

    void unicode(string& out) {
        unsigned c = unit();
        if (c >= 0xd800 && c <= 0xdbff) {
            if (text.substr(pos, 2) != "\\u") fail("missing low surrogate");
            pos += 2;
            const unsigned low = unit();
            if (low < 0xdc00 || low > 0xdfff) fail("invalid low surrogate");
            c = 0x10000 + ((c - 0xd800) << 10) + low - 0xdc00;
        } else if (c >= 0xdc00 && c <= 0xdfff) {
            fail("unpaired low surrogate");
        }
        if ((c < 32 && c != 9 && c != 10) || (c >= 0x7f && c <= 0x9f)
            || c == 0xfffe || c == 0xffff) {
            fail("forbidden text character");
        }
        if (c < 0x80) {
            out += static_cast<char>(c);
            return;
        }
        const int tail = c < 0x800 ? 1 : c < 0x10000 ? 2 : 3;
        const unsigned prefix = tail == 1 ? 0xc0 : tail == 2 ? 0xe0 : 0xf0;
        out += static_cast<char>(prefix | (c >> (6 * tail)));
        for (int k = tail - 1; k >= 0; --k) {
            out += static_cast<char>(0x80 | ((c >> (k * 6)) & 63));
        }
    }

    string quoted() {
        if (!eat('"')) fail("expected a string");
        string result;
        int lines = 1;
        while (pos < text.size()) {
            char c = text[pos++];
            if (c == '"') {
                if (result.empty()) fail("empty string");
                return result;
            }
            if (static_cast<unsigned char>(c) < 32) fail("unescaped control character");
            if (c != '\\') result += c;
            else {
                if (pos == text.size()) fail("incomplete escape");
                c = text[pos++];
                switch (c) {
                    case '/': case '"': case '\\': result += c; break;
                    case 'n': result += '\n'; break;
                    case 't': result += '\t'; break;
                    case 'u': unicode(result); break;
                    default: fail("unsupported escape");
                }
            }
            if (result.back() == '\n' && ++lines > 32) fail("text exceeds 32 lines");
            if (result.size() > 2048) fail("text exceeds 2048 bytes");
        }
        fail("unterminated string");
    }

    template<class F> void object(F member) {
        expect('{');
        if (eat('}')) return;
        std::set<string> keys;
        do {
            auto key = quoted();
            if (!keys.insert(key).second) fail("duplicate key '" + key + "'");
            expect(':');
            member(key);
        } while (eat(','));
        expect('}');
    }

    template<class F> void array(F item) {
        expect('[');
        if (eat(']')) return;
        do { item(); } while (eat(','));
        expect(']');
    }

    void node() {
        string id, label;
        if (at('"')) id = quoted();
        else {
            object([&](const string& key) {
                if (key == "id") id = quoted();
                else if (key == "label") label = quoted();
                else fail("unknown node key '" + key + "'");
            });
            if (id.empty()) fail("node requires id");
        }
        graph.node(id, std::move(label), true);
    }

    void edge() {
        string from, to, label;
        if (eat('[')) {
            from = quoted();
            expect(',');
            to = quoted();
            if (eat(',')) label = quoted();
            expect(']');
        } else {
            object([&](const string& key) {
                if (key == "from") from = quoted();
                else if (key == "to") to = quoted();
                else if (key == "label") label = quoted();
                else fail("unknown edge key '" + key + "'");
            });
            if (from.empty() || to.empty()) fail("edge requires from and to");
        }
        graph.edge(from, to, label);
    }

    void direction(const string& d) {
        const auto parsed = parse_direction(d);
        if (!parsed) fail("direction needs tb, bt, lr, rl or auto");
        graph.direction = *parsed;
    }

public:
    explicit Reader(string_view source) : text(source) {}

    Graph parse() {
        object([&](const string& key) {
            if (key == "title") graph.title = quoted();
            else if (key == "direction") direction(quoted());
            else if (key == "nodes") array([&] { node(); });
            else if (key == "edges") array([&] { edge(); });
            else if (key == "schema") fail("expected graph JSON, not a layout report");
            else fail("unknown graph key '" + key + "'");
        });
        space();
        if (pos != text.size()) fail("unexpected content following graph");
        return graph.finish();
    }
};

}  // namespace

Graph json_graph(string_view source) { return Reader(source).parse(); }

}  // namespace rankline::input
