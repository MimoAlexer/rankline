#include "graph.hpp"

#include <algorithm>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <streambuf>
#include <string>
#include <string_view>
#include <vector>

namespace {

using namespace rankline;
using std::string;
using std::string_view;
const string bom = "\xef\xbb\xbf";

// Only a small window of the source is ever addressable. Seeking fails
// and is recorded even if the reader clears the error and recovers.
class Pipe final : public std::streambuf {
    string_view text;
    std::size_t sent = 0;
    std::vector<char> window;
    bool interrupted;

    int_type underflow() override {
        if (gptr() != egptr()) return traits_type::to_int_type(*gptr());
        if (sent == text.size()) {
            if (interrupted) throw std::runtime_error("interrupted pipe");
            return traits_type::eof();
        }
        const auto n = std::min(window.size(), text.size() - sent);
        std::copy_n(text.data() + sent, n, window.data());
        sent += n;
        setg(window.data(), window.data(), window.data() + n);
        return traits_type::to_int_type(*gptr());
    }

    pos_type seekoff(off_type, std::ios_base::seekdir, std::ios_base::openmode) override {
        sought = true;
        return pos_type(-1);
    }

    pos_type seekpos(pos_type, std::ios_base::openmode) override {
        sought = true;
        return pos_type(-1);
    }

public:
    bool sought = false;
    Pipe(string_view source, std::size_t chunk, bool fail = false)
        : text(source), window(chunk), interrupted(fail) {}
    bool drained() const { return sent == text.size() && gptr() == egptr(); }
};

void check(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

void equal_graph(const Graph& a, const Graph& b) {
    check(a.title == b.title && a.direction == b.direction && a.nodes.size() == b.nodes.size() &&
          a.edges == b.edges && a.edge_labels == b.edge_labels, "graph or metadata changed");
    for (std::size_t i = 0; i < a.nodes.size(); ++i)
        check(a.nodes[i].id == b.nodes[i].id && a.nodes[i].label == b.nodes[i].label,
              "node ID or label changed");
}

void valid(Format expected, const string& text, std::size_t chunk = 1) {
    std::istringstream original(text);
    const auto reference = parse(original, expected);
    Pipe pipe(text, chunk);
    std::istream input(&pipe);
    Format resolved = Format::automatic;
    const auto detected = parse(input, Format::automatic, &resolved);
    check(!pipe.sought && pipe.drained(), "automatic parser sought or left bytes unread");
    check(resolved == expected, "wrong automatic input format");
    equal_graph(reference, detected);
}

void reject(Format expected, const string& text, string_view reason = {}, bool interrupt = false) {
    for (auto mode : {expected, Format::automatic}) {
        Pipe pipe(text, 257, interrupt);
        std::istream input(&pipe);
        string message;
        try { parse(input, mode); }
        catch (const std::runtime_error& error) { message = error.what(); }
        check(!pipe.sought, "sought on an error path");
        check(!message.empty(), "malformed or interrupted input accepted");
        if (message.find(reason) == string::npos)
            throw std::runtime_error("missing diagnostic for " + string(reason) + " in " + message);
    }
}

void entry_points() {
    std::istringstream rank("strict -> x");
    const auto graph = parse(rank);
    check(graph.nodes.size() == 2 && graph.nodes[0].id == "strict" &&
          graph.edges == std::vector<Edge>{{0,1}}, "default parser no longer reads Rank");
    std::istringstream json(R"({"edges":[["strict","x"]]})");
    equal_graph(graph, parse(json, Format::automatic));

    for (auto [format, text] : std::vector<std::pair<Format, string>>{
             {Format::rank, "strict -> x"}, {Format::dot, "digraph { \"strict\" -> x }"},
             {Format::json, R"({"edges":[["strict","x"]]})"}, {Format::csv, "from,to\nstrict,x"}}) {
        Pipe pipe(text, 1);
        std::istream input(&pipe);
        Format resolved = Format::automatic;
        equal_graph(graph, parse(input, format, &resolved));
        check(resolved == format && !pipe.sought && pipe.drained(), "explicit parser regression");
        reject(format, text + "\n", {}, true);
    }
}

void prefixes() {
    valid(Format::rank, bom + "\r\n # {from,to}\r\n\ttitle \"One, two\"\r\ndirection rl\n"
                        "node \"東京\" \"Gate\"\n\"東京\" -> end \"part 1\\npart 2\"");
    for (const string id : {"strict", "DiGrApH", "strictly", "digraph.v2", "digraph-next",
                            "graph", "node", "direction", "source", "target", "kind"}) {
        valid(Format::rank, "# digraph {x}\n\t" + id + " -> x\n");
        valid(Format::rank, id + "->x # from,to");
    }
    valid(Format::rank, "\"source,target\" -> \"{json}\" \"# not a comment\"");
    valid(Format::rank, "\"from\" -> \"to\"\nnode \"quoted, ID\"");
    valid(Format::dot, bom + "\r\n# source,target\r\n// title \"Rank\"\r\n/* {json}\r\n */"
                       "StRiCt/* split */DiGrApH g { rankdir=LR; label=\"Phase 1\"; "
                       "a[label=\"α\"]; a -> b [label=\"join\"]; }");
    valid(Format::dot, " \t# lead\nDiGrApH{a->b}");
    valid(Format::dot, "STRICT\n# comment\nDIGRAPH\n\"quoted name\"\n{ \"strict\" -> a }");
    valid(Format::dot, "// not a header\n/*a*/digraph/*b*/{a; b -> c}");
    // DOT permits a numeric graph name next to the keyword. The same
    // punctuation may instead belong to a longer Rank identifier.
    for (const string suffix : {"-1", ".5", "-.5", "-10.25"}) {
        const string head = "DiGraph" + suffix;
        valid(Format::dot, head + "{a -> b}");
        valid(Format::dot, head + "\n{ a }");
        valid(Format::rank, head + "->a");
        valid(Format::rank, head + "\t -> a");
    }
    valid(Format::csv, bom + "\r\r\n\n\"target\",label,\"kind\",source,direction\r"
                       ",\"Graph, title\",graph,,bt\r,Start,node,a,\r"
                       "b,\"line 1\r\nline \"\"two\"\"\",edge,a,");
    valid(Format::json, bom + "\r\r\n \t{\r\"nodes\": [\"a\", {\"id\":\"b\", \"label\":\"β\"}],\n"
                        "\"edges\": [[\"a\",\"b\",\"\\ud83c\\udf0d\"]], \"direction\": \"auto\"}");
    valid(Format::json, string(70001, '\n') + R"({"nodes":["after blank lines"]})", 127);
    valid(Format::json, string(70001, ' ') + R"({"nodes":["first"]})", 31);
    valid(Format::json, "{\"nodes\":[" + string(70001, '\t') + "\"last\"]}", 4096);
}

// Enumerate every header shape, column order, alias and independent
// choice of quoted fields. The data row follows the same permutation.
void csv_headers() {
    int cases = 0;
    const string values[]{"first", "second", "edge", "\"a, \"\"quoted\"\" label\"", ""};
    for (const string from : {"source", "from"}) for (const string to : {"target", "to"}) {
        const string fields[]{from, to, "kind", "label", "direction"};
        for (int mask = 0; mask < 8; ++mask) {
            std::vector<int> order{0,1};
            for (int i = 0; i < 3; ++i) if (mask & (1 << i)) order.push_back(2+i);
            do {
                for (int quoted = 0; quoted < (1 << order.size()); ++quoted) {
                    string header, row;
                    for (std::size_t j = 0; j < order.size(); ++j) {
                        const int i = order[j];
                        if (!header.empty()) {
                            header += ',';
                            row += ',';
                        }
                        if (quoted & (1 << j)) header += '"' + fields[i] + '"';
                        else header += fields[i];
                        row += values[i];
                    }
                    valid(Format::csv, header + '\r' + row, 1 + cases % 11);
                    ++cases;
                }
            } while (std::next_permutation(order.begin(), order.end()));
        }
    }
    check(cases == 20576, "missing CSV permutations");
}

void validation() {
    reject(Format::rank, "");
    reject(Format::rank, bom + "# nothing else\n");
    reject(Format::rank, "a -> b\rc -> d", "invalid UTF-8");
    reject(Format::rank, "# prefix\nnode a\nnode a", "duplicate node declaration");
    reject(Format::rank, string("# bad byte ") + char(0xff) + "\na -> b", "invalid UTF-8");
    reject(Format::rank, string("a -> b\n#") + char(0), "invalid UTF-8");
    reject(Format::dot, "/* unterminated\ndigraph {a}");
    reject(Format::dot, "# prefix\nstrict digraph {a -- b}", "directed edge");
    reject(Format::dot, "digraph { a -> b; } garbage", "unexpected text");
    reject(Format::csv, "# comment\nsource,target\na,b");
    reject(Format::csv, "from,to,source\na,b,c");
    reject(Format::csv, "\"to\",from\rfirst", "too few fields");
    reject(Format::csv, "source,target,label\na,b,\"unterminated", "unterminated");
    reject(Format::json, "# comment\n{\"nodes\":[\"a\"]}");
    reject(Format::json, R"({"nodes":["a"],"nodes":["b"]})", "duplicate key");
    reject(Format::json, R"({"nodes":["\u0001"]})", "forbidden text character");
    reject(Format::json, R"({"schema":1,"nodes":["a"]})", "layout report");
}

void limits() {
    const string allowed = "node a #" + string(65536 - 8, 'x');
    valid(Format::rank, allowed, 127);
    reject(Format::rank, allowed + 'x', "65536");
    reject(Format::dot, "digraph {a}" + string(65536, ' '), "65536");
    reject(Format::csv, "source,target\n" + string(65536, 'x') + ",a", "65536");

    constexpr std::size_t limit = 8 * 1024 * 1024;
    const string last = "strict -> final\n";
    const string line = "#" + string(65534, ' ') + '\n';
    string rank;
    for (int i = 0; i < 127; ++i) rank += line;
    rank += "#" + string(65534 - last.size(), ' ') + '\n' + last;
    check(rank.size() == limit, "wrong Rank boundary fixture");
    valid(Format::rank, rank, 4093);
    rank += ' ';
    reject(Format::rank, rank, "8 MiB");

    const string json = R"({"nodes":["end"]})";
    string padded = bom + string(limit - bom.size() - json.size(), ' ') + json;
    valid(Format::json, padded, 4093);
    padded += '\n';
    reject(Format::json, padded, "8 MiB");
}

}  // namespace

int main() {
    try {
        entry_points();
        prefixes();
        csv_headers();
        validation();
        limits();
    } catch (const std::exception& error) {
        std::cerr << "Automatic input test failed. " << error.what() << '\n';
        return 1;
    }
    std::cout << "Automatic input passed on nonseekable streams, 20576 CSV headers and byte limits\n";
}
