#include "stability.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace rankline;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

// Symbol numbers stay fixed across drawings. Dense vertex indices do not.
// All nodes deliberately have the same label.
const std::array<std::string, 4> names{"007", "7", "A B", "λ"};

struct Drawing {
    Graph graph;
    Layout layout;
    std::array<int, 4> index{}, rank{}, position{};
    std::vector<std::vector<int>> rows;

    Drawing(const std::vector<int>& order, int cuts) {
        index.fill(-1);
        for (int i = 0; i < 4; ++i) {
            if (std::find(order.begin(), order.end(), i) == order.end()) continue;
            index[i] = static_cast<int>(graph.nodes.size());
            graph.nodes.push_back({names[i], "label"});
        }
        int route = static_cast<int>(graph.nodes.size());
        for (int i = 0; i < static_cast<int>(order.size()); ++i) {
            if (i == 0 || (cuts & (1 << (i - 1)))) {
                rows.emplace_back();
                layout.layers.push_back({route++});
            }
            const int id = order[i];
            rank[id] = static_cast<int>(rows.size()) - 1;
            position[id] = i;
            rows.back().push_back(id);
            layout.layers.back().push_back(index[id]);
            layout.layers.back().push_back(route++);
        }
        // The saved-order parser traverses chains by original head ID.
        std::sort(rows.begin(), rows.end());
    }
};

void compare(const Drawing& a, const Drawing& b) {
    const auto s = stability(a.graph, a.layout, b.graph, b.layout);
    const auto common = [&](int i) { return a.index[i] >= 0 && b.index[i] >= 0; };
    std::size_t shared = 0, moved = 0;
    std::uint64_t pairs = 0, inversions = 0;
    int first = -1, second = -1;
    std::array<int, 4> best{};
    for (int i = 0; i < 4; ++i) {
        if (!common(i)) continue;
        ++shared;
        if (a.rank[i] != b.rank[i]) {
            const auto& m = s.moved_layers.at(moved++);
            check(m.id == names[i] && m.before == a.rank[i] && m.after == b.rank[i],
                  "wrong moved node or rank");
        }
        // Enumerate unordered pairs directly, without grouping or sorting.
        for (int j = 0; j < i; ++j) {
            if (!common(j) || a.rank[i] != a.rank[j] || b.rank[i] != b.rank[j]) continue;
            ++pairs;
            const int left = a.position[i] < a.position[j] ? i : j;
            const int right = left == i ? j : i;
            if (b.position[left] < b.position[right]) continue;
            ++inversions;
            // The earliest inversion-ending node in each group follows
            // an increasing prefix. Its latest inverted partner must be
            // its immediate predecessor among comparable nodes.
            const std::array<int, 4> key{a.rank[i], b.rank[i], a.position[right], -a.position[left]};
            if (first < 0 || key < best) {
                first = left;
                second = right;
                best = key;
            }
        }
    }
    check(s.shared_nodes == shared && s.moved_layers.size() == moved, "shared and moved counts");
    check(s.comparable_pairs == pairs && s.inversions == inversions, "pairwise stability");

    check(s.witness.has_value() == (inversions != 0), "missing or spurious inversion witness");
    if (s.witness) {
        const auto& w = *s.witness;
        check(w.first == names[first] && w.second == names[second] &&
              w.before_layer == a.rank[first] && w.after_layer == b.rank[first],
              "wrong first adjacent reversal");
    }

    const auto saved = alignment(a.graph, a.layout, b.graph);
    SavedOrder expected;
    for (const auto& row : a.rows) {
        if (row.size() < 2) continue;
        auto& chain = expected.chains.emplace_back();
        for (int id : row) {
            if (b.index[id] < 0) expected.missing.push_back(names[id]);
            else {
                chain.push_back(b.index[id]);
                ++expected.matched;
            }
        }
    }
    std::sort(expected.missing.begin(), expected.missing.end());
    check(saved.chains == expected.chains && saved.missing == expected.missing &&
          saved.matched == expected.matched, "saved order differs after matching IDs");
}

void exhaustive() {
    std::vector<Drawing> cases;
    for (int mask = 1; mask < 16; ++mask) {
        std::vector<int> ids;
        for (int i = 0; i < 4; ++i) if (mask & (1 << i)) ids.push_back(i);
        do {
            for (int cuts = 0; cuts < (1 << (ids.size() - 1)); ++cuts)
                cases.emplace_back(ids, cuts);
        } while (std::next_permutation(ids.begin(), ids.end()));
    }
    check(cases.size() == 316, "incomplete ordered partition set");
    for (const auto& a : cases) for (const auto& b : cases) compare(a, b);
}

void wide() {
    Graph all, partial;
    Layout forward, backward, shifted;
    forward.layers.resize(1);
    backward.layers.resize(1);
    partial.nodes.push_back({"00000", "new"});
    shifted.layers = {{0}, {}};
    const auto name = [](int i) { return std::to_string(10000 + i); };
    for (int i = 0; i < 10000; ++i) {
        all.nodes.push_back({name(i), "old"});
        forward.layers[0].push_back(i);
        backward.layers[0].push_back(9999 - i);
        if (i % 4 != 3) {
            shifted.layers[1].push_back(static_cast<int>(partial.nodes.size()));
            partial.nodes.push_back({name(i), "renamed"});
        }
    }
    backward.initial_layers = forward.layers;  // Compare the final drawing only.
    const auto reversed = stability(all, forward, all, backward);
    check(reversed.shared_nodes == 10000 && reversed.moved_layers.empty() &&
          reversed.comparable_pairs == 49995000 && reversed.inversions == 49995000,
          "10000-node reversal");
    check(reversed.witness && reversed.witness->first == name(0) &&
          reversed.witness->second == name(1) && reversed.witness->before_layer == 0 &&
          reversed.witness->after_layer == 0, "first of many reversals");

    // Remove every fourth ID including the old chain head. The survivors
    // move together, so every remaining pair is still comparable.
    const auto s = stability(all, backward, partial, shifted);
    check(s.shared_nodes == 7500 && s.moved_layers.size() == 7500 &&
          s.comparable_pairs == 28121250 && s.inversions == 28121250, "shifted reversal");
    check(s.witness && s.witness->first == name(9998) && s.witness->second == name(9997) &&
          s.witness->before_layer == 0 && s.witness->after_layer == 1, "shifted witness");
    const auto saved = alignment(all, backward, partial);
    check(saved.chains.size() == 1 && saved.chains[0].size() == 7500 &&
          saved.matched == 7500 && saved.missing.size() == 2500, "partial alignment");
    for (int i = 0; i < 7500; ++i) {
        const auto& move = s.moved_layers[i];
        check(move.id == name(i + i / 3) && move.before == 0 && move.after == 1,
              "moved node ordering");
        check(saved.chains[0][i] == 7500 - i, "saved dense indices");
    }
    for (int i = 0; i < 2500; ++i)
        check(saved.missing[i] == name(4 * i + 3), "missing node ordering");

    Layout almost = forward;
    std::swap(almost.layers[0][9998], almost.layers[0][9999]);
    const auto last = stability(all, forward, all, almost);
    check(last.inversions == 1 && last.witness && last.witness->first == name(9998) &&
          last.witness->second == name(9999), "single reversal at the end");
}

}  // namespace

int main() {
    exhaustive();
    wide();
    std::cout << "Stability, reversal witnesses and alignment passed on 99856 layout pairs and 10000-wide reversals\n";
}
