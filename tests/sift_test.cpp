#include "sift_oracle.hpp"

namespace {

Layout verify(int n, const Edges& edges, int passes, int radius,
              std::size_t budget = 0, const Edges& before = {}, const Rows& saved = {}) {
    const auto base = layout(n, edges, passes, budget, before, saved);
    const auto result = layout(n, edges, passes, budget, before, saved, radius);
    const auto& stats = result.sifting;
    check(!base.sifting.radius && !base.sifting.trials && !base.sifting.moves &&
          base.sifting.crossings_before == base.crossings_after, "default must not sift");
    check(stats.radius == radius && stats.crossings_before == base.crossings_after,
          "wrong insertion baseline");
    check(result.paths == base.paths && result.initial_layers == base.initial_layers &&
          result.precedence == base.precedence && result.reused == base.reused &&
          result.crossings_before == base.crossings_before, "layout metadata changed");
    check(result.search.reserved == base.search.reserved && result.search.work == base.search.work &&
          result.search.exact_runs == base.search.exact_runs, "changed exact budget");
    Oracle oracle(base);
    if (passes && radius && !base.optimal) {
        for (std::size_t r = 0; r < oracle.rows.size(); ++r) oracle.row(r, radius);
        for (std::size_t r = oracle.rows.size(); r-- > 0;) oracle.row(r, radius);
    }
    check(result.layers == oracle.rows && result.crossings_after == oracle.total, "wrong insertion");
    check(stats.moves == oracle.moves && stats.trials == oracle.trials, "wrong insertion statistics");
    check(result.optimal == (base.optimal || !oracle.total), "wrong proof status");
    return result;
}

void exhaustive() {
    int cases = 0;
    Count moves = 0;
    for (int mask = 0; mask < 512; ++mask) {
        if (((mask | (mask >> 3) | (mask >> 6)) & 7) != 7) continue;
        Edges edges, extended{{0,6},{6,0},{3,7},{7,3},{0,9},{1,8},
                              {3,8},{3,9},{4,8},{4,9},{5,8},{5,9}};
        for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) {
            if (!(mask & (1 << (3*i + j)))) continue;
            edges.emplace_back(i, 3+j);
            extended.emplace_back(i == 0 && j == 1 ? 6 : i, j == 0 && i == 1 ? 7 : 3+j);
        }
        moves += verify(6, edges, 1, 1).sifting.moves;
        moves += verify(6, edges, 2, 2, 0, {{2,0},{4,5}}).sifting.moves;

        // Two SCCs with noncontiguous member IDs, two long routes, rules
        // attached to non-owner members, and a projected saved chain.
        std::sort(extended.begin(), extended.end());
        moves += verify(10, extended, 1, 3, 0, {{6,1},{5,7}}, {{9,8}}).sifting.moves;
        ++cases;
    }
    check(cases == 343 && moves, "incomplete insertion coverage");
}

void regression() {
    // The first step past a neighbor gives no benefit. Passing two
    // neighbors puts vertex 2 first and reduces the score by one.
    Edges edges{{0,8},{0,11},{0,12},{1,9},{1,12},{2,10},{2,11},
                {3,12},{4,12},{5,12},{6,12},{7,12}};
    const Edges rules{{8,9},{9,10},{10,11},{11,12}};
    const auto short_move = verify(13, edges, 8, 1, default_exact_budget, rules);
    const auto improved = verify(13, edges, 8, 2, default_exact_budget, rules);
    check(short_move.crossings_after == 7 && !short_move.sifting.moves, "adjacent optimum");
    check(improved.sifting.crossings_before == 7 && improved.crossings_after == 6 &&
          improved.sifting.moves == 1 && improved.sifting.trials == 52 &&
          improved.layers[0] == Row{2,0,1,3,4,5,6,7}, "bounded insertion");

    // The exact subproblem can leave stale local positions in the solver.
    edges.insert(edges.end(), {{13,15},{13,16},{14,15},{14,16}});
    const auto mixed = verify(17, edges, 8, 2, 32, rules);
    check(mixed.search.parts == 2 && mixed.search.exact_runs == 1 &&
          mixed.sifting.crossings_before == 8 && mixed.crossings_after == 7, "local exact positions");
}

void signed_gains() {
    // All three source barycenters equal 2. Moving 2 left past 1 costs
    // one crossing before passing 0 saves two. Rule 0<1 blocks the other
    // improving insertion, which would move 0 to the far right.
    const Edges edges{{0,4},{0,5},{0,6},{1,3},{1,7},{2,3},{2,4},{2,8}};
    const Edges rules{{0,1},{3,4},{4,5},{5,6},{6,7},{7,8}};
    const auto result = verify(9, edges, 8, 2, 0, rules);
    check(result.sifting.crossings_before == 10 && result.crossings_after == 9 &&
          result.sifting.moves == 1 && result.layers[0] == Row{2,0,1}, "negative prefix");

    // After one pass, vertex 0 can pass an isolated block and vertex 3.
    // Reaching zero proves optimality without another exact search.
    const auto clear = verify(6, {{0,5},{1,5},{3,4}}, 1, 2, 0, {{2,3},{4,5}});
    check(clear.sifting.crossings_before == 1 && clear.crossings_after == 0 &&
          clear.sifting.moves == 1 && clear.optimal && !clear.search.work, "zero from insertion");
}

void limits() {
    const Edges square{{0,2},{0,3},{1,2},{1,3}};
    verify(4, square, 0, 24);
    verify(4, square, 1, 0);
    const auto proven = verify(4, square, 1, 24, 32);
    check(proven.optimal && !proven.sifting.trials, "positive exact result must be skipped");
    verify(4, {{0,3},{1,2}}, 1, 24);
    verify(4, square, 1, 24, 0, {{0,1},{2,3}});
    for (int radius : {-1, 25}) {
        bool failed = false;
        try { layout(4, square, 1, 0, {}, {}, radius); }
        catch (const std::invalid_argument&) { failed = true; }
        check(failed, "invalid radius accepted");
    }

    // Isolated vertices have zero gain. Each row contributes two sweeps
    // times two directions times the sum of (width - distance).
    const Edges wide{{0,9998},{0,9999},{1,9998},{1,9999}};
    const auto flat = layout(10000, wide, 1, 0, {}, {}, maximum_sift_radius);
    check(flat.sifting.trials == 4 * (24 * 9998 - 300 + 1) && !flat.sifting.moves &&
          flat.crossings_after == 1, "wide row trial limit");
}

}  // namespace

int main() {
    exhaustive();
    regression();
    signed_gains();
    limits();
    std::cout << "Sifting passed on 1029 small layouts, constrained insertions, SCCs and long routes\n";
}
