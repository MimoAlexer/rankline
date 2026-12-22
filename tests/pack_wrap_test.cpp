#include "wrap_fit.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace rankline;
using Cost = std::int64_t;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

struct Sheet {
    int columns, header, min_width;
    Viewport target;
};

struct Candidate {
    int width;
    std::vector<Viewport> tiles;
};

// Full placement at defaults and each numeric width, without using measure,
// breakpoints or the target viewport to pick the direction of a tile.
std::vector<Candidate> enumerate(const std::vector<WrapInput>& inputs) {
    std::vector<Candidate> candidates;
    for (int width = 120; width >= 0; --width) {
        if (width > 0 && width < 8) continue;
        Candidate candidate{width, {}};
        for (const auto& input : inputs) {
            auto options = input.options;
            options.wrap_columns = width;
            const auto scene = place(input.graph, input.layout, input.direction, options);
            candidate.tiles.push_back({scene.width, scene.height});
        }
        candidates.push_back(std::move(candidate));
    }
    return candidates;
}

// Enumerate row breaks directly. Area and column ties within a width cannot
// change its fit score. Widths themselves tie by defaults, then widest.
Cost cost(const Candidate& candidate, const Sheet& sheet) {
    const int n = static_cast<int>(candidate.tiles.size());
    Cost best = std::numeric_limits<Cost>::max();
    for (int c = 1; c <= n; ++c) {
        if (sheet.columns && c != std::min(sheet.columns, n)) continue;
        std::vector<int> widths((n + c - 1) / c, 24), heights(widths.size());
        for (int i = 0; i < n; ++i) {
            widths[i / c] += candidate.tiles[i].width + 24;
            heights[i / c] = std::max(heights[i / c], candidate.tiles[i].height);
        }
        const int width = std::max(sheet.min_width, *std::max_element(widths.begin(), widths.end()));
        int height = sheet.header + 24;
        for (int row : heights) height += row + 24;
        const Cost score = std::max(Cost(width) * sheet.target.height, Cost(height) * sheet.target.width);
        check(score == fit_cost({width, height}, sheet.target), "wrong exact scale score");
        best = std::min(best, score);
    }
    return best;
}

int cases = 0, improvements = 0, widest_ties = 0, defaults = 0;

void compare(const std::vector<WrapInput>& inputs, const std::vector<Sheet>& sheets) {
    const auto candidates = enumerate(inputs);
    for (const Sheet& sheet : sheets) {
        Cost best = cost(candidates.back(), sheet);
        int winner = 0, tied = 0;
        for (const auto& candidate : candidates) {
            if (!candidate.width) continue;
            const auto score = cost(candidate, sheet);
            if (score < best) {
                best = score;
                winner = candidate.width;
                tied = 0;
            } else if (score == best) {
                ++tied;
            }
        }
        const auto plan = choose_sheet_width(inputs, sheet.columns, sheet.header,
                                             sheet.min_width, sheet.target);
        if (plan.cost != best || plan.choice.columns != winner) {
            std::cerr << "Case " << cases << " expected width " << winner << " and cost " << best
                      << ", got " << plan.choice.columns << " and " << plan.cost << '\n';
            throw std::runtime_error("sheet wrap disagrees with all-width placement");
        }
        check(plan.choice.measured >= 2 && plan.choice.measured <= 114, "invalid measured width count");
        ++cases;
        improvements += winner != 0;
        widest_ties += winner != 0 && tied > 0;
        defaults += winner == 0 && tied > 0;
    }
}

void fixtures() {
    const std::vector<Graph> tiles{
        {"", Direction::tb, {{"a", "Go"}}, {}, {}},
        {"", Direction::tb, {{"b", "Open"}, {"c", "Done"}}, {{0,1}},
         {"Receive the remaining invoices and reconcile the outstanding amounts with the ledger"}},
        {"", Direction::tb,
         {{"d", "Collect 👩🏽‍🔧 updates across sites"}, {"e", "Check\t各地の工場と確認する"},
          {"f", "Ask for corrections"}, {"g", "Publish the final report\nand the supporting notes"}},
         {{0,1},{0,3},{1,1},{1,2},{2,1},{2,3}},
         {"Review", "Expedited request approved before the review period", "Hold for another week",
          "", "返送/検証/再確認 — repeat until approved", "Release"}},
        {"", Direction::tb, {{"h", "Author"}, {"i", "Draft"}, {"j", "Review"}, {"k", "Verify"},
                              {"l", "File"}, {"m", "Announce"}},
         {{0,1},{0,2},{0,5},{1,3},{2,3},{3,4},{4,5}},
         {"", "", "The owner may issue an interim announcement while checks run", "", "OK", "", ""}},
        {"", Direction::tb, {{"n", std::string(119, 'W') + "界"}}, {}, {}}
    };
    std::vector<Layout> layouts;
    for (const auto& g : tiles)
        layouts.push_back(layout(static_cast<int>(g.nodes.size()), g.edges, 4));
    const std::vector<Sheet> sheets{
        {0, 0, 420, {640, 1100}}, {0, 59, 810, {1920, 760}}, {0, 91, 1152, {790, 790}},
        {1, 0, 420, {480, 1450}}, {2, 59, 912, {960, 540}}, {3, 91, 1456, {800, 1250}},
        {10000, 0, 420, {1000000, 999983}}
    };
    for (auto spacing : {Spacing::compact, Spacing::normal, Spacing::roomy}) {
        Placement options;
        options.spacing = spacing;
        options.port_gap = spacing == Spacing::compact ? 10 : spacing == Spacing::normal ? 12 : 48;
        for (auto dir : {Direction::automatic, Direction::tb, Direction::lr, Direction::bt, Direction::rl}) {
            std::vector<WrapInput> inputs;
            for (std::size_t i = 0; i < tiles.size(); ++i)
                inputs.push_back({tiles[i], layouts[i], dir, options});
            compare(inputs, sheets);
            if (dir == Direction::automatic) {
                // The final tile in the complete sheet can change at almost
                // every width. Also exercise scans with many skippable widths.
                inputs.pop_back();
                compare(inputs, sheets);
                compare({inputs[0]}, {{0, 0, 420, {800, 600}}});
                compare({inputs[1]}, {{0, 59, 420, {500, 1200}}, {1, 0, 420, {1400, 520}}});
            }
        }
    }
}

}  // namespace

int main() {
    fixtures();
    check(improvements > 0 && widest_ties > 0 && defaults > 0, "missing width tie or improvement cases");
    std::cout << "Packed wrap passed for " << cases << " sheets at all 114 settings, "
              << improvements << " improvements, " << widest_ties << " widest ties and "
              << defaults << " default ties\n";
}
