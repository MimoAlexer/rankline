#include "layout.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;
using Edges = std::vector<Edge>;
using Row = std::vector<int>;
using Rows = std::vector<Row>;

void check(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

// All fixtures below have at most one nontrivial exact subproblem.
void charges(const Layout& l, std::size_t reserved, std::size_t work) {
    check(l.search.reserved == reserved && reserved <= l.search.budget, "wrong reservation");
    check(l.search.work == work && work <= reserved, "wrong exact charge");
    check(l.search.exact_runs == (work ? 1 : 0), "wrong number of exact searches");
}

// Direct inversion count on dense real IDs, checking the two rank permutations
// and every requested relation independently of the implementation.
std::uint64_t score(const Rows& rows, const Edges& edges, const Edges& before) {
    check(rows.size() == 2 && rows[0].size() == rows[1].size(), "wrong rank sizes");
    int n = static_cast<int>(rows[0].size());
    Row pos(2 * n, -1);
    for (int r = 0; r < 2; ++r) {
        for (int i = 0; i < n; ++i) {
            int v = rows[r][i];
            check(r * n <= v && v < (r + 1) * n && pos[v] == -1, "invalid permutation");
            pos[v] = i;
        }
    }
    for (auto [a, b] : before) check(pos[a] < pos[b], "precedence violation");
    std::uint64_t total = 0;
    for (std::size_t i = 0; i < edges.size(); ++i) {
        auto [a, b] = edges[i];
        for (std::size_t j = 0; j < i; ++j) {
            auto [c, d] = edges[j];
            total += (pos[a] - pos[c]) * (pos[b] - pos[d]) < 0;
        }
    }
    return total;
}

struct Relation {
    Edges rules;
    Rows orders;
};

// Try all six permutations under each possible set of directed comparisons.
// Deduplicating identical solution sets leaves the 19 labeled partial orders.
std::vector<Relation> relations(int base) {
    Edges comparisons;
    for (int a = base; a < base + 3; ++a)
        for (int b = base; b < base + 3; ++b)
            if (a != b) comparisons.emplace_back(a, b);
    std::vector<Relation> unique;
    for (int mask = 0; mask < 64; ++mask) {
        Relation rel;
        for (int i = 0; i < 6; ++i)
            if (mask & (1 << i)) rel.rules.push_back(comparisons[i]);
        Row order{base, base + 1, base + 2};
        do {
            auto index = [&](int v) { return std::find(order.begin(), order.end(), v); };
            bool allowed = true;
            for (auto [a, b] : rel.rules)
                if (index(a) >= index(b)) allowed = false;
            if (allowed) rel.orders.push_back(order);
        } while (std::next_permutation(order.begin(), order.end()));
        auto same = [&](const Relation& seen) { return seen.orders == rel.orders; };
        if (!rel.orders.empty() && std::none_of(unique.begin(), unique.end(), same))
            unique.push_back(std::move(rel));
    }
    check(unique.size() == 19, "incomplete precedence oracle");
    return unique;
}

void exhaustive() {
    int tested = 0, initial_zero = 0, early_zero = 0;
    const auto left = relations(0), right = relations(3);
    for (int mask = 0; mask < 512; ++mask) {
        // Require all three targets on the second rank.
        if (((mask | (mask >> 3) | (mask >> 6)) & 7) != 7) continue;
        Edges edges;
        for (int bit = 0; bit < 9; ++bit)
            if (mask & (1 << bit)) edges.emplace_back(bit / 3, 3 + bit % 3);

        for (const auto& a : left) {
            for (const auto& b : right) {
                if (a.rules.empty() && b.rules.empty()) continue;
                Edges before = a.rules;
                before.insert(before.end(), b.rules.begin(), b.rules.end());
                const Rows initial{a.orders.front(), b.orders.front()};
                auto baseline = score(initial, edges, before), minimum = baseline;
                for (const auto& x : a.orders)
                    for (const auto& y : b.orders)
                        minimum = std::min(minimum, score({x, y}, edges, before));
                try {
                    auto result = layout(6, edges, 1, default_exact_budget, before);
                    check(result.initial_layers == initial && result.crossings_before == baseline,
                          "wrong constrained baseline");
                    check(result.optimal && result.crossings_after == minimum &&
                          score(result.layers, edges, before) == minimum, "wrong constrained optimum");
                    const auto cost = a.orders.size() * b.orders.size() * (6 + edges.size());
                    if (!baseline) {
                        ++initial_zero;
                        charges(result, 0, 0);
                    } else {
                        // A zero-budget run isolates the initial whole-graph
                        // sweep. A later component split cannot save a global
                        // exact run when the whole graph fits the budget.
                        bool swept = false;
                        if (!minimum) {
                            auto trial = layout(6, edges, 1, 0, before);
                            charges(trial, 0, 0);
                            swept = trial.crossings_after == 0 && !trial.search.parts;
                        }
                        early_zero += swept;
                        charges(result, cost, swept ? 0 : cost);
                    }
                } catch (const std::exception& error) {
                    std::string context = "graph mask " + std::to_string(mask);
                    for (auto [u, v] : before)
                        context += " " + std::to_string(u) + "<" + std::to_string(v);
                    throw std::runtime_error(context + ": " + error.what());
                }
                ++tested;
            }
        }
    }
    check(tested == 123480, "missing graph/order combinations");
    check(initial_zero && early_zero, "missing zero-work cases");
}

void blocks_and_routes() {
    // 4 before 3 orders the entire {2,3} SCC. The routes 0->5 and 1->5
    // must keep their original IDs even as they move around the SCC.
    const Edges edges{{0, 1}, {0, 2}, {0, 4}, {0, 5}, {1, 0}, {1, 3}, {1, 4},
                      {1, 5}, {2, 3}, {2, 5}, {3, 2}, {3, 5}, {4, 5}};
    const Edges before{{0, 1}, {2, 3}, {4, 3}};
    const Rows initial{{0, 1}, {4, 2, 3, 6, 7}, {5}};
    auto zero = layout(6, edges, 0, maximum_exact_budget, before);
    check(zero.initial_layers == initial && zero.layers == initial &&
          zero.crossings_before == 3 && zero.crossings_after == 3 && !zero.optimal &&
          zero.search.reserved == 0 && zero.search.work == 0, "zero-pass SCC baseline");
    check(zero.paths.at(3) == Row{0, 6, 5} && zero.paths.at(7) == Row{1, 7, 5},
          "routing vertex order");
    auto original = layout(6, edges, 8);
    check(original.precedence.empty() && original.initial_layers.empty() &&
          original.paths == zero.paths, "unexpected unconstrained metadata or path changes");
    const Edges repeated{{4, 3}, {0, 1}, {2, 3}, {0, 1}, {4, 3}};
    auto result = layout(6, edges, 8, default_exact_budget, repeated);
    check(result.precedence == before && result.initial_layers == initial &&
          result.paths == zero.paths && result.optimal &&
          result.crossings_after == 1 && result.layers == Rows{{0, 1}, {6, 4, 2, 3, 7}, {5}},
          "orders not preserved around a fixed block");
    // 4!/2 legal middle orders. The enclosing ranks each have one order.
    // Work counts all SCC members, both routing vertices, and each segment.
    constexpr int cost = 12 * ((2 + 5 + 6) + (5 + 1 + 5));
    charges(result, cost, cost);
    auto shortfall = layout(6, edges, 8, cost - 1, before);
    charges(shortfall, 0, 0);
    check(!shortfall.optimal, "over-budget SCC proof");
}

void connected_by_rules() {
    // The links are disconnected as a graph, but the rules force one
    // inversion between the first two. Splitting those links would lose it.
    Edges edges;
    for (int i = 0; i < 6; ++i) edges.emplace_back(i, i + 6);
    const Edges before{{0, 1}, {7, 6}};
    auto result = layout(12, edges, 8, default_exact_budget, before);
    check(result.search.parts == 5 && result.crossings_before == 1 &&
          result.crossings_after == 1 && result.optimal &&
          score(result.layers, edges, before) == 1, "lost crossing between connected parts");
    charges(result, 6, 6);  // Two fixed sources, two fixed targets and two links.
    // A single relation halves each rank's 6! possible orders.
    constexpr int cost = 360 * 360 * 18;
    auto whole = layout(12, edges, 8, cost, before);
    charges(whole, cost, cost);
    check(whole.optimal && whole.crossings_after == 1 && whole.search.parts == 0,
          "missed affordable whole-graph proof");
}

void wide_heuristic() {
    constexpr int n = 48;
    Edges edges, before;
    for (int i = 0; i < n; ++i) {
        int j = (17 * i + 13) % n;
        edges.emplace_back(i, n + j);
        edges.emplace_back(i, n + (j + 1) % n);
    }
    for (int i = 0; i < n; i += 3) {
        before.emplace_back(i + 1, i);
        before.emplace_back(i + 2, i + 1);
        before.emplace_back(n + i, n + i + 2);
    }
    std::sort(edges.begin(), edges.end());
    std::sort(before.begin(), before.end());
    auto zero = layout(2 * n, edges, 0, 0, before);
    auto previous = score(zero.layers, edges, before);
    for (int passes : {1, 2, 8, 24}) {
        auto result = layout(2 * n, edges, passes, 0, before);
        check(result.initial_layers == zero.layers && result.crossings_before == zero.crossings_after &&
              result.search.work == 0 && result.crossings_after <= previous &&
              result.crossings_after == score(result.layers, edges, before), "invalid wide heuristic");
        previous = result.crossings_after;
    }
    check(previous < zero.crossings_after, "wide heuristic failed to improve");
}

void wide_chains() {
    constexpr int n = 5000;
    constexpr int cost = 3 * n;
    constexpr auto inversions = std::uint64_t{n} * (n - 1) / 2;
    Edges edges, rules;
    for (int i = 0; i < n; ++i) edges.emplace_back(i, 2 * n - 1 - i);
    for (int base : {0, n})
        for (int i = 1; i < n; ++i) rules.emplace_back(base + i - 1, base + i);

    // One legal order per rank. Every pair of matching edges crosses.
    auto forced = layout(2 * n, edges, 1, cost, rules);
    check(forced.optimal && forced.crossings_before == inversions &&
          forced.crossings_after == inversions && forced.layers == forced.initial_layers,
          "fully ordered reverse matching");
    charges(forced, cost, cost);
    auto shortfall = layout(2 * n, edges, 1, cost - 1, rules);
    check(!shortfall.optimal && shortfall.crossings_after == inversions, "chain budget cutoff");
    charges(shortfall, 0, 0);

    // Replace the middle comparison with a diamond. Only the two middle
    // sources can exchange positions, saving exactly one crossing.
    constexpr int mid = n / 2;
    rules.erase(rules.begin() + mid);
    rules.emplace_back(mid - 1, mid + 1);
    rules.emplace_back(mid, mid + 2);
    std::sort(rules.begin(), rules.end());
    auto diamond = layout(2 * n, edges, 1, 2 * cost, rules);
    check(diamond.optimal && diamond.crossings_before == inversions &&
          diamond.crossings_after == inversions - 1 &&
          diamond.layers[0][mid] == mid + 1 && diamond.layers[0][mid + 1] == mid,
          "middle diamond in long chains");
    charges(diamond, 2 * cost, 2 * cost);

    // Only one comparison on the left leaves 5000!/2 orders. The fixed
    // right chain keeps every link connected and forces a positive minimum.
    Edges sparse{{0, 1}};
    for (int i = 1; i < n; ++i) sparse.emplace_back(n + i - 1, n + i);
    auto over = layout(2 * n, edges, 1, maximum_exact_budget, sparse);
    check(!over.optimal && over.crossings_after > 0 && over.crossings_after <= inversions,
          "failed to bound sparse extension enumeration");
    charges(over, 0, 0);
}

void contradictions() {
    auto reject = [](const Edges& edges, const Edges& before) {
        for (int passes : {0, 8}) {
            try {
                layout(4, edges, passes, default_exact_budget, before);
            } catch (const std::runtime_error&) {
                continue;
            }
            throw std::runtime_error("accepted inconsistent precedence");
        }
    };
    reject({}, {{-1, 0}});
    reject({}, {{1, 4}});
    reject({}, {{1, 1}});
    reject({}, {{0, 1}, {1, 2}, {2, 0}});
    reject({{0, 1}}, {{0, 1}});                      // Different ranks
    reject({{0, 2}, {2, 0}}, {{2, 0}});            // Reversed SCC members
    reject({{0, 2}, {2, 0}}, {{0, 1}, {1, 2}});    // Splits an SCC
}

}  // namespace

int main() {
    try {
        exhaustive();
        blocks_and_routes();
        connected_by_rules();
        wide_heuristic();
        wide_chains();
        contradictions();
        std::cout << "Precedence passed for 123480 exact comparisons, work charges and 5000-wide ranks\n";
    } catch (const std::exception& error) {
        std::cerr << "Precedence test failed: " << error.what() << '\n';
        return 1;
    }
}
