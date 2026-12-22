#include "graph.hpp"

#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using namespace rankline;
using std::string;
using Names = std::map<string, string>;
using Links = std::map<std::pair<string,string>, string>;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

Graph read(const string& body) {
    std::istringstream input("strict digraph example {\n" + body + "\n}");
    return parse(input, Format::dot);
}

void reject(const string& body) {
    try { read(body); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("unexpectedly accepted DOT: " + body.substr(0, 80));
}

void compare(const Graph& g, const Names& nodes, const Links& links) {
    check(g.nodes.size() == nodes.size(), "wrong node count");
    std::size_t i = 0;
    for (const auto& [id, label] : nodes) {
        check(g.nodes[i].id == id && g.nodes[i].label == label, "wrong node order or text");
        ++i;
    }
    check(g.edges.size() == links.size() && g.edge_labels.size() == links.size(), "wrong edge count");
    i = 0;
    for (const auto& [ends, label] : links) {
        const auto [u,v] = g.edges[i];
        check(g.nodes.at(u).id == ends.first && g.nodes.at(v).id == ends.second,
              "wrong directed pair or edge order");
        check(g.edge_labels[i] == label, "wrong edge label");
        ++i;
    }
}

void products() {
    const string ids[]{"a","b","c","d"};
    string groups[16];
    for (int mask = 0; mask < 16; ++mask) {
        groups[mask] = "{ ";
        for (int i = 3; i >= 0; --i)
            if (mask & (1 << i)) groups[mask] += ids[i] + ", \"" + ids[i] + "\"; ";
        groups[mask] += "}";
    }
    // Membership alone determines the adjacency matrix. Exercise every
    // overlap, self-link, duplicate and empty endpoint in a three-set chain.
    for (int a = 0; a < 16; ++a) for (int b = 0; b < 16; ++b) for (int c = 0; c < 16; ++c) {
        const auto g = read("keep; " + groups[a] + " -> SuBgRaPh {" + groups[b] +
                            "} -> " + groups[c] + " [label=arc]");
        Names nodes{{"keep","keep"}};
        Links links;
        for (int i = 0; i < 4; ++i) {
            if ((a|b|c) & (1 << i)) nodes[ids[i]] = ids[i];
            for (int j = 0; j < 4; ++j) {
                if (((a & (1 << i)) && (b & (1 << j))) ||
                    ((b & (1 << i)) && (c & (1 << j))))
                    links[{ids[i],ids[j]}] = "arc";
            }
        }
        compare(g, nodes, links);
    }
}

void nesting() {
    const auto g = read(R"dot(
        graph [label="Index" rankdir=RL] node [shape=box] edge [color=red]
        subgraph { orphan [label="Only here"]; {} }
        { { a [label="A\nα"] a -> b -> c [label=inside] }
            -> subgraph {d; e; d} [label=middle]
          "subgraph"; /* } -> { */ b
        } -> { x -> y [label=right] } -> "two words" [color=blue][label="outer → step"];
        a -> b; a -> x [label="outer → step"]
    )dot");
    check(g.title == "Index" && g.direction == Direction::rl, "outer graph settings changed");
    Names names{{"orphan","Only here"},{"a","A\nα"},{"two words","two words"}};
    for (const auto& id : {"b","c","d","e","subgraph","x","y"}) names[id] = id;
    Links arcs{{{"a","b"},"inside"}, {{"b","c"},"inside"}, {{"x","y"},"right"}};
    for (const auto& u : {"a","b","c"}) for (const auto& v : {"d","e"})
        arcs[{u,v}] = "middle";
    for (const auto& u : {"a","b","c","d","e","subgraph"}) for (const auto& v : {"x","y"})
        arcs[{u,v}] = "outer → step";
    for (const auto& u : {"x","y"}) arcs[{u,"two words"}] = "outer → step";
    compare(g, names, arcs);

    compare(read("a -> {} -> b -> {c} -> {} -> {d -> e} [label=tag]"),
            {{"a","a"},{"b","b"},{"c","c"},{"d","d"},{"e","e"}},
            {{{"b","c"},"tag"},{{"d","e"},""}});
    compare(read("{a->b} -> b [label=tag]; {a[label=New]}"),
            {{"a","New"},{"b","b"}}, {{{"a","b"},"tag"},{{"b","b"},"tag"}});
    for (const auto& bad : {
        "subgraph named {a}", "a -> subgraph named {b}", "a -> subgraph",
        "{a; rankdir=RL}", "{a; graph [label=t]}", "{{node [shape=box]; a}}",
        "a -> {edge [color=red]; b}", "a -> {b; label=title}", "{a; color=red}",
        "{a -> b [label=x]} -> b [label=y]", "{a b}->c[label=x]; b->{c}[label=y]",
        "{a[label=x]} -> {a[label=y]}", "{a -> }", "{a -> {b}", "{a} ->", "{} -> {}"
    }) reject(bad);

    const auto nested = [](int depth) {
        return "begin -> " + string(depth, '{') + "end" + string(depth, '}');
    };
    compare(read(nested(32)), {{"begin","begin"},{"end","end"}}, {{{"begin","end"},""}});
    reject(nested(33));
}

// Fixed-width IDs give the same order as numeric indexing.
string group(char prefix, int count) {
    string result = "{";
    for (int i = 0; i < count; ++i) result += prefix + std::to_string(1000+i) + " ";
    return result + "}";
}

void grid(const Graph& g, int left, int right, const string& label = {}) {
    check(int(g.nodes.size()) == left+right && int(g.edges.size()) == left*right &&
          g.edge_labels.size() == g.edges.size(), "incorrect expansion at limit");
    for (int i = 0; i < left*right; ++i) {
        check(g.edges[i] == Edge{i/right, left + i%right} && g.edge_labels[i] == label,
              "wrong pair or label at limit");
    }
}

void limits() {
    const string full = group('a',200) + " -> " + group('b',250) + ";\n";
    grid(read(full), 200, 250);
    reject(full + "a1000 -> {a1000}");

    const string label(2048, 'x');
    const string expanded = group('a',64) + " -> " + group('b',64) + " [label=\"" + label + "\"];\n";
    // 4096 distinct labels fill exactly 8 MiB. Reusing the same labels
    // cannot charge them again. One extra byte on a new edge must fail.
    grid(read(expanded + expanded), 64, 64, label);
    reject(expanded + "{a1000} -> a1000 [label=x]");

    // 99 * 10000 + 9800 + 100 + 100. Repeated members coalesce within
    // an endpoint, repeated products count again, plain arcs are exempt.
    const auto left = group('a',100), right = group('b',100);
    string million = "a1000 -> b1000;\n";
    const string square = "{" + left + " a1000} -> " + right + ";\n";
    for (int i = 0; i < 99; ++i) million += square;
    million += group('a',98) + " -> " + right + ";\n";
    million += left + " -> b1000; a1000 -> " + right + ";\n";
    grid(read(million), 100, 100);
    reject(million + "subgraph { {a1000} -> b1000 }");
}

}  // namespace

int main() {
    try {
        products();
        nesting();
        limits();
    } catch (const std::exception& e) {
        std::cerr << "DOT groups test failed. " << e.what() << '\n';
        return 1;
    }
    std::cout << "DOT groups passed on 4096 set triples, nested links, labels and expansion limits\n";
}
