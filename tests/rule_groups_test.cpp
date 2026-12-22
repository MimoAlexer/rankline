#include "graph.hpp"

#include <array>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <tuple>

namespace {
using namespace rankline;
using std::string;
using Names = std::vector<string>;
using Edges = std::vector<Edge>;
using Rows = std::vector<std::vector<int>>;
using Events = std::vector<std::tuple<char, string, string>>;

void check(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

Graph visible(const Names& names) {
    Graph graph;
    for (const auto& id : names) graph.nodes.push_back({id, id});
    return graph;
}

SavedOrder reuse(const string& rules, const Graph& graph) {
    std::istringstream input(rules);
    return read_saved_order(input, graph);
}

Events strict(const string& rules) {
    std::istringstream input(rules);
    Events events;
    read_order(input,
        [&](const string& a, const string& b) { events.emplace_back('<', a, b); },
        [&](const string& a, const string& b) { events.emplace_back('=', a, b); });
    return events;
}

template<class Action>
void reject(Action action, const char* reason) {
    try {
        action();
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::runtime_error(reason);
}

void syntax() {
    const string a = "a = < #", z = "β\"\\";
    const string input = "\xef\xbb\xbf# rules\r\n\t\r\n"
        R"("a = < #" = gone = "β\"\\")" " # < ignored\r\n"
        R"("β\"\\"<gone<"a = < #")" "\r\n"
        "gone = node = gone\nnode=gone";
    const Events expected{{'=',a,"gone"},{'=',"gone",z},{'<',z,"gone"},{'<',"gone",a},
                          {'=',"gone","node"},{'=',"node","gone"},{'=',"node","gone"}};
    check(strict(input) == expected, "wrong ordered callback stream");
    const auto result = reuse(input, visible({"A", a, "node", z}));
    check(result.layer_pairs == Edges{{1,2},{2,3}} && result.chains == Rows{{3,1}}
          && result.matched == 3 && result.missing == Names{"gone"}, "lost quoted IDs or missing bridge");

    std::istringstream legacy("a<b<c");
    int count = 0;
    read_order(legacy, [&](const string&, const string&) { ++count; });
    check(count == 2, "legacy order callback");
    reject([] {
        std::istringstream unsupported("a=b");
        read_order(unsupported, [](const string&, const string&) {});
    }, "equality silently ignored without a handler");
    string limit;
    for (int i = 0; i < 24; ++i) limit += "🌱";
    check(strict("a=\"" + limit + "\"") == Events{{'=',"a",limit}}, "96-byte peer ID");
    const Names malformed{"a", "=a", "a=", "a=#b", "a==b", "a=b<d", "a<b=d", "a<=b",
                          "a = b = c < d", "a=b c", "a=b=b", "a=\"a\"", "a=3", "a=\"\"",
                          "a=\"b", "a=\"b\\q\"", "a=\"b\\n\"", "a=\"b\\t\"", "a=b\n#\xff",
                          "a=\"" + limit + "x\"", string(97, 'x') + "=b"};
    const auto absent = visible({"new"});
    for (const auto& rule : malformed) {
        reject([&] { strict(rule); }, "strict parser accepted malformed rule");
        reject([&] { reuse(rule, absent); }, "reuse ignored malformed hidden rule");
    }
    // Equality cycles are harmless. Directed cycles and branches must be
    // detected even when all referenced nodes have disappeared.
    for (const auto* rule : {"x<x", "x<y<z<x", "x<y\nx<z", "x<y\nz<y"})
        reject([&] { reuse(string("x=y=z=x\n") + rule, absent); }, "invalid hidden order chain");
}

void exhaustive() {
    constexpr int n = 5;
    const Names ids{"a","c","e","g","i"};
    const Rows linked{{2,1},{3,0,4}};  // Heads e and g in canonical ID order.
    const string chain_text = "a<i\ne<c\ng<a\na<i\n";
    for (unsigned mask = 0; mask < 1024; ++mask) {
        // Compute connectivity by bit-matrix closure before projecting any
        // IDs. Isolated IDs are invisible to matching until a rule names them.
        std::array<unsigned, n> reach{};
        unsigned touched = 0, bit = 1;
        string rules;
        for (int u = 0; u < n; ++u) for (int v = u + 1; v < n; ++v, bit <<= 1) {
            if (!(mask & bit)) continue;
            reach[u] |= 1u << v;
            reach[v] |= 1u << u;
            touched |= (1u << u) | (1u << v);
            rules += ids[v] + "=" + ids[u] + "\n";
        }
        for (int k = 0; k < n; ++k)
            for (auto& row : reach) if (row & (1u << k)) row |= reach[k];

        for (unsigned shown = 0; shown < 32; ++shown) {
            Names names;
            std::array<int, n> index{};
            for (int i = 0; i < n; ++i) {
                index[i] = -1;
                if (shown & (1u << i)) {
                    index[i] = static_cast<int>(names.size());
                    names.push_back(ids[i]);
                }
                // Unrelated nodes interleave with matched IDs.
                names.emplace_back(1, static_cast<char>('b' + 2 * i));
            }
            const auto graph = visible(names);
            Edges adjacent;
            for (int i = 0; i < n; ++i) if (index[i] >= 0) {
                for (int j = i + 1; j < n; ++j) {
                    if (index[j] < 0 || !(reach[i] & (1u << j))) continue;
                    adjacent.emplace_back(index[i], index[j]);
                    break;
                }
            }
            for (bool mixed : {false, true}) {
                Rows chains;
                if (mixed) for (const auto& chain : linked) {
                    auto& row = chains.emplace_back();
                    for (int v : chain) if (index[v] >= 0) row.push_back(index[v]);
                }
                Names missing;
                std::size_t matched = 0;
                for (int i = 0; i < n; ++i) if (mixed || (touched & (1u << i))) {
                    if (index[i] < 0) missing.push_back(ids[i]);
                    else ++matched;
                }
                const auto saved = reuse(mixed ? chain_text + rules : rules, graph);
                if (saved.chains != chains || saved.layer_pairs != adjacent ||
                    saved.matched != matched || saved.missing != missing)
                    throw std::runtime_error("projection mismatch for graph " + std::to_string(mask)
                        + ", visible mask " + std::to_string(shown) + (mixed ? " with order" : ""));
            }
        }
    }
}

void limits() {
    const auto small = visible({"a","b","c"});
    string rules;
    for (int i = 0; i < 12500; ++i) rules += "a=b=c\nc<b<a\n";
    check(strict(rules).size() == 50000, "listed pairs were deduplicated too early");
    const auto at_limit = reuse(rules, small);
    check(at_limit.matched == 3 && at_limit.chains == Rows{{2,1,0}}
          && at_limit.layer_pairs == Edges{{0,1},{1,2}}, "50,000 listed pairs");
    for (const auto* extra : {"a=b", "c<b"}) {
        reject([&] { strict(rules + extra); }, "separate pair limits");
        reject([&] { reuse(rules + extra, small); }, "saved duplicate bypassed pair limit");
    }

    // Five-byte IDs keep each 9,999-pair line below 64 KiB.
    Names ids;
    string groups, order, split;
    Edges ascending;
    Rows descending(1);
    for (int i = 0; i < 10000; ++i) {
        ids.push_back("v" + std::to_string(10000 + i).substr(1));
        if (i) {
            ascending.emplace_back(i - 1, i);
            split += i == 5000 ? '\n' : (i < 5000 ? '=' : '<');
        }
        split += ids.back();
    }
    for (int i = 9999; i >= 0; --i) {
        descending.front().push_back(i);
        if (i != 9999) {
            groups += '=';
            order += '<';
        }
        groups += ids[i];
        order += ids[i];
    }
    const auto deep = groups + "\n" + order;
    const auto all = reuse(deep, visible(ids));
    check(all.matched == 10000 && all.missing.empty() && all.layer_pairs == ascending
          && all.chains == descending, "deep order or equality chain");
    const auto ends = visible({ids.front(), ids.back()});
    const auto two = reuse(deep, ends);
    const Names missing(ids.begin() + 1, ids.end() - 1);
    check(two.layer_pairs == Edges{{0,1}} && two.chains == Rows{{1,0}}
          && two.matched == 2 && two.missing == missing, "9,998 missing bridges");

    // Neither operator alone reaches the saved-ID cap.
    const auto disjoint = reuse(split, ends);
    check(disjoint.layer_pairs.empty() && disjoint.chains == Rows{{1}}
          && disjoint.matched == 2 && disjoint.missing == missing, "disjoint ID accounting");
    for (const auto* extra : {"\nv4999=extra", "\nv9999<extra"})
        reject([&] { reuse(split + extra, ends); }, "separate saved-ID limits");
}
}  // namespace

int main() {
    try {
        syntax();
        exhaustive();
        limits();
        std::cout << "Saved equality groups passed 65536 projections and both combined limits\n";
    } catch (const std::exception& ex) {
        std::cerr << "Saved equality test failed: " << ex.what() << '\n';
        return 1;
    }
}
