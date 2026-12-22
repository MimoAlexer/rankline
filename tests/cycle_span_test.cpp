#include "cycle_span.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;
using Edges = std::vector<Edge>;
using Order = std::vector<int>;
using Span = std::uint64_t;
int cases = 0, permutations = 0;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

Order slots(int n, const Order& order) {
    Order index(n, -1);
    for (int i = 0; i < int(order.size()); ++i) index.at(order[i]) = i;
    return index;
}

bool legal(const Order& index, const Edges& rules) {
    for (auto [u,v] : rules)
        if (index[u] >= 0 && index[v] >= 0 && index[u] >= index[v]) return false;
    return true;
}

Span cost(const Order& index, const Edges& edges) {
    Span total = 0;
    for (auto [u,v] : edges) {
        const int x = index[u], y = index[v];
        if (x >= 0 && y >= 0) total += std::max(x,y) - std::min(x,y);
    }
    return total;
}

// Scan permutations in ordinary ID order. The first legal one supplies
// the baseline and the first strict minimum supplies the expected order.
void exact(int n, const Edges& edges, const Edges& rules) {
    auto groups = components(n, edges);
    const auto input = groups;
    const auto report = compact_cycles(groups, edges, rules);
    check(groups.component_of == input.component_of && groups.components.size() == input.components.size(),
          "SCC identity changed");
    Span before = 0, after = 0;
    std::size_t record = 0;
    for (int c = 0; c < int(input.components.size()); ++c) {
        auto order = input.components[c];
        if (order.size() == 1) {
            check(groups.components[c] == order, "singleton changed");
            continue;
        }
        Span initial = 0, best = std::numeric_limits<Span>::max();
        Order winner;
        do {
            const auto index = slots(n, order);
            if (!legal(index, rules)) continue;
            ++permutations;
            const auto span = cost(index, edges);
            if (winner.empty()) initial = span;
            if (span < best) {
                best = span;
                winner = order;
            }
        } while (std::next_permutation(order.begin(), order.end()));
        check(!winner.empty() && groups.components[c] == winner, "wrong optimum or lexicographic tie");
        const auto& item = report.components.at(record++);
        check(item.component == c && item.optimal && item.before == initial && item.after == best,
              "wrong exact per-component report");
        before += initial;
        after += best;
    }
    check(report.components.size() == record && report.before == before && report.after == after,
          "wrong total span or extra components");
    ++cases;
}

Edges mask_graph(int n, int mask, bool loops) {
    Edges result;
    int bit = 0;
    for (int i = 0; i < n; ++i) for (int j = 0; j < n; ++j)
        if ((loops || i != j) && (mask & (1 << bit++))) result.emplace_back(i,j);
    return result;
}

void exhaustive() {
    std::vector<Edges> rules;
    for (int mask = 0; mask < 64; ++mask) {
        const auto candidate = mask_graph(3, mask, false);
        Order order{0,1,2};
        do {
            if (legal(slots(3, order), candidate)) {
                rules.push_back(candidate);
                break;
            }
        } while (std::next_permutation(order.begin(), order.end()));
    }
    check(rules.size() == 25, "incomplete acyclic rule corpus");
    for (int mask = 0; mask < 512; ++mask) {
        const auto edges = mask_graph(3, mask, true);
        for (const auto& rule : rules) exact(3, edges, rule);
    }
    for (int mask = 0; mask < 4096; ++mask) {
        const auto edges = mask_graph(4, mask, false);
        exact(4, edges, {});
        exact(4, edges, {{3,0},{3,1},{0,2}});
    }
    // Interleaved SCC IDs, singleton loops, repeated rules and a cycle of
    // cross-component rules that must never constrain internal permutations.
    exact(9, {{0,4},{0,6},{1,1},{2,5},{3,3},{4,0},{4,8},{5,2},{5,7},{6,4},{7,2},{8,2},{8,6}},
          {{6,0},{6,0},{7,5},{0,2},{2,0},{1,4},{4,1}});
    std::mt19937 gen(167);
    for (int trial = 0; trial < 12; ++trial) {
        Edges edges;
        for (int i = 0; i < 8; ++i) for (int j = 0; j < 8; ++j)
            if (j == (i+1)%8 || gen()%5 == 0) edges.emplace_back(i,j);
        exact(8, edges, trial%2 ? Edges{{5,0},{7,1},{0,3}} : Edges{});
    }
}

void boundary() {
    // Reciprocal links along a scrambled path give the lower bound 2*(n-1).
    // Only the forward and reversed paths achieve it, even with self-loops.
    const Order path{4,1,6,8,2,11,9,7,3,5,10,0};
    Edges edges{{0,0},{7,7}};
    for (int i = 1; i < 12; ++i) {
        edges.emplace_back(path[i-1],path[i]);
        edges.emplace_back(path[i],path[i-1]);
    }
    std::sort(edges.begin(), edges.end());
    for (bool constrained : {false,true}) {
        auto groups = components(12, edges);
        const auto report = compact_cycles(groups, edges, constrained ? Edges{{4,0}} : Edges{});
        const Order expected = constrained ? path : Order(path.rbegin(),path.rend());
        const Order initial = constrained ? Order{1,2,3,4,0,5,6,7,8,9,10,11}
                                          : Order{0,1,2,3,4,5,6,7,8,9,10,11};
        check(groups.components[0] == expected && report.after == 22 &&
              report.before == cost(slots(12, initial), edges), "wrong 12-member optimum");
        check(report.components.size() == 1 && report.components[0].optimal,
              "12-member solution should be certified");
    }
}

void heuristic(int n) {
    Edges edges;
    for (int i = 0; i < n; ++i) {
        edges.emplace_back(i, (i+1)%n);
        edges.emplace_back(i, (i+5)%n);
        edges.emplace_back(i, (i+n-5)%n);
    }
    std::sort(edges.begin(), edges.end());
    const Edges rules{{n-1,0},{0,1}};
    Order first(n);
    std::iota(first.begin(), first.end(), 0);
    std::rotate(first.begin(), first.begin()+2, first.end());
    auto a = components(n, edges), b = a;
    const auto answer = compact_cycles(a, edges, rules);
    const auto repeat = compact_cycles(b, edges, rules);
    check(a.components == b.components && answer.after == repeat.after, "nondeterministic heuristic");
    check(a.components.size() == 1 && a.component_of == Order(n,0), "large SCC identity changed");
    const auto& order = a.components.front();
    const auto index = slots(n, order);
    check(int(order.size()) == n && std::find(index.begin(), index.end(), -1) == index.end() &&
          legal(index, rules), "missing member or illegal heuristic order");
    check(answer.before == cost(slots(n, first), edges) && answer.after == cost(index, edges) &&
          answer.after <= answer.before, "incorrect or regressing heuristic span");
    check(answer.components.size() == 1 && !answer.components[0].optimal &&
          answer.components[0].before == answer.before && answer.components[0].after == answer.after,
          "wrong heuristic proof status or summary");
}

void many_pairs() {
    Edges edges, rules;
    for (int i = 0; i < 10000; ++i) {
        edges.emplace_back(i,(i+5000)%10000);
        if (i < 5000 && i%2) rules.emplace_back(i+5000,i);
    }
    auto groups = components(10000, edges);
    const auto answer = compact_cycles(groups, edges, rules);
    check(answer.components.size() == 5000 && answer.before == 10000 && answer.after == 10000,
          "wrong disconnected span");
    for (int i = 0; i < 5000; ++i) {
        const auto& record = answer.components[i];
        check(groups.components.at(i) == (i%2 ? Order{i+5000,i} : Order{i,i+5000}) &&
              record.component == i && record.optimal && record.before == 2 && record.after == 2,
              "wrong disconnected pair");
    }
}

void reject(const Edges& rules) {
    const Edges edges{{0,1},{1,2},{2,0},{3,3}};
    auto groups = components(4, edges);
    try { compact_cycles(groups, edges, rules); }
    catch (const std::invalid_argument&) { return; }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("accepted invalid cycle order rules");
}

}  // namespace

int main() {
    try {
        exhaustive();
        boundary();
        heuristic(13);
        heuristic(257);
        many_pairs();
        reject({{0,0}});
        reject({{3,3}});
        reject({{-1,0}});
        reject({{1,4}});
        reject({{0,1},{1,0}});
        reject({{1,2},{0,1},{2,0}});
    } catch (const std::exception& e) {
        std::cerr << "Cycle span failed after " << cases << " cases. " << e.what() << '\n';
        return 1;
    }
    std::cout << "Cycle span passed on " << cases << " graphs and rule sets, " << permutations
              << " legal permutations, the 12/13 cutoff and 5000 disconnected pairs\n";
}
