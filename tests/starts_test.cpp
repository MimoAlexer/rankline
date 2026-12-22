#include "sift_oracle.hpp"

namespace {

bool contains(const Row& row, int v) {
    return std::find(row.begin(), row.end(), v) != row.end();
}

// Use the original member pairs directly. Repeatedly remove the first
// remaining block whose predecessors are already present in the output.
Row legal_order(Rows pending, const Edges& before) {
    Row result;
    while (!pending.empty()) {
        auto ready = std::find_if(pending.begin(), pending.end(), [&](const Row& block) {
            for (auto [a, b] : before) {
                if (contains(block, b) && !contains(block, a) && !contains(result, a)) return false;
            }
            return true;
        });
        check(ready != pending.end(), "oracle found a cyclic block constraint");
        result.insert(result.end(), ready->begin(), ready->end());
        pending.erase(ready);
    }
    return result;
}

Rows seed(int start, const Layout& base, const Rows& canonical, const Rows& best) {
    if (start == 1) return base.layers;
    if (start == 2) return canonical;
    Rows proposed = start == 3 ? canonical : best;
    for (std::size_t r = 0; r < proposed.size(); ++r) {
        if ((start == 5 && r % 2) || (start == 6 && !(r % 2))) continue;
        Rows blocks;
        for (int v : proposed[r]) {
            if (v >= static_cast<int>(base.component_of.size())) blocks.push_back({v});
            else {
                const auto& group = base.components[base.component_of[v]];
                if (v == group.front()) blocks.push_back(group);
            }
        }
        check(join(blocks) == proposed[r], "invalid SCC in seed source");
        const std::size_t chunk = start <= 4 ? blocks.size() : start <= 6 ? 2 : start - 4;
        Rows reversed;
        for (std::size_t i = 0; i < blocks.size(); i += chunk)
            for (auto j = std::min(i + chunk, blocks.size()); j > i; --j)
                reversed.push_back(blocks[j-1]);
        proposed[r] = legal_order(std::move(reversed), base.precedence);
    }
    return proposed;
}

struct Attempt {
    Count before, after, trials, moves;
};

void unchanged(const Layout& base, const Layout& result) {
    check(result.paths == base.paths && result.components == base.components &&
          result.component_of == base.component_of && result.initial_layers == base.initial_layers &&
          result.layer_groups == base.layer_groups && result.precedence == base.precedence &&
          result.reused == base.reused && result.crossings_before == base.crossings_before,
          "changed input constraints or routes");
    const auto& a = base.search;
    const auto& b = result.search;
    check(a.budget == b.budget && a.reserved == b.reserved && a.work == b.work &&
          a.exact_runs == b.exact_runs && a.sections == b.sections && a.parts == b.parts,
          "changed exact search or budget");
    check(base.compaction.has_value() == result.compaction.has_value(), "changed compaction mode");
    if (base.compaction) {
        const auto& u = *base.compaction;
        const auto& v = *result.compaction;
        check(u.initial_ranks == v.initial_ranks && u.routing_before == v.routing_before &&
              u.routing_after == v.routing_after && u.moved_components == v.moved_components &&
              u.warm_components == v.warm_components && u.shifts == v.shifts,
              "changed compaction statistics");
    }
}

// Extend the independent history once, but invoke production afresh at
// every K. Compare all earlier attempts, including discarded and tied runs.
Layout verify(int n, const Edges& edges, int passes, int radius, std::size_t budget = 0,
              const Edges& before = {}, const Rows& saved = {}, bool compact = false,
              const Edges& peers = {}) {
    const auto base = layout(n, edges, passes, budget, before, saved, 0, compact, peers);
    const auto canonical = layout(n, edges, 0, budget, before, saved, 0, compact, peers);
    check(base.sifting.starts == 1 && !base.sifting.winner && base.sifting.runs.empty(),
          "unexpected default start statistics");
    check(canonical.crossings_after == base.crossings_before, "noncanonical zero-pass order");
    Rows best = base.layers;
    Count cost = base.crossings_after, trials = 0, moves = 0;
    int winner = 0;
    std::vector<Attempt> history;
    Layout result;
    for (int k = 1; k <= 8; ++k) {
        if (passes && !base.optimal && cost) {
            Oracle oracle(base);
            oracle.rows = seed(k, base, canonical.layers, best);
            oracle.total = oracle.score();
            const Count initial = oracle.total;
            check(initial != Oracle::invalid, "illegal seed");
            for (std::size_t r = 0; r < oracle.rows.size(); ++r) oracle.row(r, radius);
            for (std::size_t r = oracle.rows.size(); r-- > 0;) oracle.row(r, radius);
            check(oracle.total == oracle.score() && oracle.total <= initial, "oracle recount");
            history.push_back({initial, oracle.total, oracle.trials, oracle.moves});
            trials += oracle.trials;
            moves += oracle.moves;
            if (!winner || oracle.total < cost) {
                winner = k;
                cost = oracle.total;
                best = std::move(oracle.rows);
            }
        }

        result = layout(n, edges, passes, budget, before, saved, radius, compact, peers, k);
        unchanged(base, result);
        const auto& stats = result.sifting;
        check(stats.radius == radius && stats.starts == k && stats.winner == winner &&
              stats.crossings_before == base.crossings_after, "wrong start or winner");
        check(stats.trials == trials && stats.moves == moves, "wrong cumulative attempts");
        check(stats.runs.size() == (k == 1 ? 0 : history.size()), "wrong run trace length");
        for (std::size_t i = 0; i < stats.runs.size(); ++i) {
            const auto& actual = stats.runs[i];
            const auto& expected = history[i];
            check(actual.crossings_before == expected.before && actual.crossings_after == expected.after &&
                  actual.trials == expected.trials && actual.moves == expected.moves,
                  "start history differs from independent scan");
        }
        check(result.layers == best && result.crossings_after == cost, "wrong incumbent or tie");
        check(result.optimal == (base.optimal || !cost), "incorrect optimality claim");
    }
    return result;
}

void exhaustive() {
    int cases = 0;
    for (int mask = 0; mask < 512; ++mask) {
        if (((mask | (mask >> 3) | (mask >> 6)) & 7) != 7) continue;
        Edges plain, extended{{0,6},{6,0},{3,7},{7,3},{0,9},{1,8},
                              {3,8},{3,9},{4,8},{4,9},{5,8},{5,9}};
        for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) {
            if (!(mask & (1 << (3*i + j)))) continue;
            plain.emplace_back(i, 3+j);
            extended.emplace_back(i == 0 && j == 1 ? 6 : i, j == 0 && i == 1 ? 7 : 3+j);
        }
        verify(6, plain, 1, 1);
        // Noncontiguous SCC members, two long links, duplicate block
        // constraints, a fixed member pair, and a projected saved order.
        std::sort(extended.begin(), extended.end());
        verify(10, extended, 2, 3, 0, {{6,1},{0,1},{0,6},{5,7}}, {{9,8}});
        ++cases;
    }
    check(cases == 343, "incomplete bipartite coverage");
}

// Each row mask describes the outgoing links to the second rank.
// These cases exercise every winning seed, including final short groups.
void winner_case(int winner, int radius, const Row& masks, Count final_cost) {
    const int n = static_cast<int>(masks.size());
    Edges edges;
    for (int u = 0; u < n; ++u) for (int j = 0; j < n; ++j)
        if (masks[u] & (1 << j)) edges.emplace_back(u, n+j);
    const auto result = verify(2*n, edges, 1, radius);
    check(result.sifting.winner == winner && result.crossings_after == final_cost,
          "missing winning seed regression");
    check(result.sifting.runs.size() == (final_cost ? 8u : static_cast<unsigned>(winner)),
          "premature or missing zero stop");
}

void winners() {
    winner_case(1, 2, {36,7,31,31,49,14}, 37);
    winner_case(2, 2, {48,63,62,5,27,56}, 37);
    winner_case(3, 3, {8,29,30,9,3}, 12);
    winner_case(4, 1, {16,21,4,12,19}, 2);
    winner_case(5, 2, {31,1,21,28,5}, 11);
    winner_case(6, 3, {14,13,14,12}, 8);
    winner_case(7, 2, {11,8,15,4}, 3);
    winner_case(8, 2, {10,31,32,21,63,63}, 51);
    winner_case(2, 2, {12,0,1,11}, 0);
}

void boundaries() {
    const Edges square{{0,2},{0,3},{1,2},{1,3}};
    verify(4, square, 0, 24);
    verify(4, square, 1, 24, 32);
    verify(4, {{0,3},{1,2}}, 1, 24);
    verify(4, square, 1, 24, 0, {{0,1},{2,3}});
    verify(6, {{0,5},{1,5},{3,4}}, 1, 2, 0, {{2,3},{4,5}});

    const Edges mixed{{0,8},{0,11},{0,12},{1,9},{1,12},{2,10},{2,11},
                      {3,12},{4,12},{5,12},{6,12},{7,12},
                      {13,15},{13,16},{14,15},{14,16}};
    const auto split = verify(17, mixed, 8, 2, 32, {}, {{8,9,10,11,12}});
    check(split.search.exact_runs == 1 && split.search.work == 32 && split.sifting.winner,
          "missing mixed exact and heuristic case");

    // A shifted part, a source moved by compaction, and a saved order
    // joining two originally disconnected weak components.
    const Edges shifted{{0,2},{0,3},{1,2},{1,3},{2,4},{3,4},{4,5},
                        {6,8},{6,9},{7,8},{7,9},{10,5}};
    const auto compact = verify(11, shifted, 3, 4, 0, {{8,9}}, {{6,2,7}}, true, {{2,6},{3,7}});
    check(compact.compaction && compact.compaction->moved_components && !compact.reused.empty() &&
          !compact.layer_groups.empty() && compact.sifting.winner, "missing compacted rule case");

    for (auto [radius, starts] : Edges{{1,-1},{1,0},{1,9},{0,2},{0,8}}) {
        bool rejected = false;
        try { layout(4, square, 1, 0, {}, {}, radius, false, {}, starts); }
        catch (const std::invalid_argument&) { rejected = true; }
        check(rejected, "invalid start count or radius accepted");
    }
}

}  // namespace

int main() {
    exhaustive();
    winners();
    boundaries();
    std::cout << "Multiple starts passed on 686 small layouts, all eight winners and prefix checks\n";
}
