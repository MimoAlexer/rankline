#include "geometry.hpp"
#include "text.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using namespace rankline;
using Strings = std::vector<std::string>;
constexpr int first = 8, end = 121;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void threshold(const std::string& text, int width, int longest, const Strings& lines, int expected) {
    Strings result;
    int next = end;
    const int columns = wrap(text, width, result, &next);
    check(result == lines && columns == longest, "wrong wrapped lines or displayed width");
    check(next == expected, "wrong first rejected unit");
}

void breakpoints() {
    threshold("", 8, 0, {""}, end);
    threshold("short", 8, 5, {"short"}, end);
    threshold("\n東京\n\n", 8, 4, {"", "東京", "", ""}, end);
    threshold("東京大阪京都", 8, 8, {"東京大阪", "京都"}, 10);
    threshold("1234567\t", 8, 7, {"1234567", "    "}, 11);
    threshold("1234567\t\n12345678x", 8, 8, {"1234567", "    ", "12345678", "x"}, 9);
    threshold("1234567🇨🇦", 8, 7, {"1234567", "🇨🇦"}, 11);
    threshold("12345👩🏽‍🔧", 8, 5, {"12345", "👩🏽‍🔧"}, 9);
    threshold("👨‍👩‍👧‍👦‍👦x", 8, 10, {"👨‍👩‍👧‍👦‍👦", "x"}, 11);
    threshold("1234567e\u0301x", 8, 8, {"1234567e\u0301", "x"}, 9);

    // At 8 the first rejected glyph is 東. At 9 it is 京. Both probes
    // rewind to the hyphen, so the displayed lines are still identical.
    threshold("ab-1234東京", 8, 8, {"ab-", "1234東京"}, 9);
    threshold("ab-1234東京", 9, 8, {"ab-", "1234東京"}, 11);
    threshold("ab-1234東京", 11, 11, {"ab-1234東京"}, end);
    threshold(std::string(119, 'x') + "\t", 119, 119, {std::string(119, 'x'), "    "}, end);
}

struct Wrapped {
    Strings lines;
    int longest = 0;
};

// Use the ordinary three-argument API at every manual width as the
// reference. Verify every proposed interval, even at widths a scan skips.
void label_group(const Strings& labels) {
    std::array<int, end> earliest;
    earliest.fill(end);
    for (const auto& label : labels) {
        std::array<Wrapped, end> manual;
        for (int w = first; w < end; ++w)
            manual[w].longest = wrap(label, w, manual[w].lines);
        for (int w = first; w < end; ++w) {
            Strings lines;
            int next = end;
            const int longest = wrap(label, w, lines, &next);
            check(w < next && next <= end, "nonadvancing label probe");
            for (int k = w; k < next; ++k)
                check(lines == manual[k].lines && longest == manual[k].longest,
                      "skipped a change in wrapped lines or width");
            earliest[w] = std::min(earliest[w], next);
        }
    }
    int probes = 0;
    for (int w = first; w < end;) {
        int next = end;
        for (const auto& label : labels) {
            Strings lines;
            wrap(label, w, lines, &next);
        }
        check(next == earliest[w], "a later label overwrote an earlier threshold");
        check(++probes <= end - first && next > w, "merged label scan failed to advance");
        w = next;
    }
}

void text_cases() {
    label_group({"123456789", "short", "1234567\t", "", "ab-1234東京"});
    label_group({"1234567\t", "ab-1234東京", "123456789", "plain"});
    label_group({std::string(121, 'X'), std::string(120, 'y')});
    const Strings units{"a", "M", "e\u0301", " ", "  ", "\t", "-", "/", "‐", "界", "🇨🇦",
                        "👍🏽", "👨‍👩‍👧‍👦‍👦", "👩🏽‍🔧", "ab", "\n", "\n\n", "🌍", "✈️"};
    std::mt19937 gen(149);
    for (int group = 0; group < 16; ++group) {
        Strings labels(4);
        for (auto& label : labels) {
            const int count = 8 + static_cast<int>(gen() % 84);
            for (int i = 0; i < count; ++i) label += units[gen() % units.size()];
        }
        label_group(labels);
    }
}

bool same(Viewport a, Viewport b) {
    return a.width == b.width && a.height == b.height;
}

// Check canvas equality against complete placement, including the distinct
// node and edge defaults at zero, which are outside the numeric scan.
void geometry(const Graph& graph, const Layout& result, Direction dir, Placement options) {
    std::array<Viewport, end> actual{};
    for (int w = 0; w < end; w = w ? w + 1 : first) {
        options.wrap_columns = w;
        const auto scene = place(graph, result, dir, options);
        actual[w] = {scene.width, scene.height};
    }
    int skipped = 0;
    for (int w = 0; w < end; w = w ? w + 1 : first) {
        int next = end;
        options.wrap_columns = w;
        const auto size = measure(graph, result, dir, options, next);
        check(same(size, actual[w]), "measured dimensions disagree with full placement");
        if (!w) continue;
        check(w < next && next <= end, "nonadvancing geometry probe");
        for (int k = w + 1; k < next; ++k)
            check(same(size, actual[k]), "skipped a canvas size change");
        skipped += next - w - 1;
    }
    check(skipped > 0, "no unchanged interval found in short graph labels");
}

Graph fixture(int n, std::vector<Edge> arcs) {
    const Strings labels{"整理/調整/再確認", "upstream👩🏽‍🔧\nsecond line", "a\tb   lookup 🇨🇦 details",
                         "reserve pending customer allocations", "a", "e\u0301lan - reprise",
                         "queue/replay/finalize-processing", "x\n\nlast line\n"};
    Graph g;
    for (int v = 0; v < n; ++v) {
        const std::string id(1, static_cast<char>('a' + v));
        g.nodes.push_back({id, labels[v % labels.size()]});
    }
    g.edges = std::move(arcs);
    for (std::size_t e = 0; e < g.edges.size(); ++e)
        g.edge_labels.push_back(e % 5 == 4 ? "" : labels[(3 * e + 2) % labels.size()]);
    return g;
}

void geometry_cases() {
    const Direction directions[]{Direction::tb, Direction::lr, Direction::bt, Direction::rl};
    const Spacing spacings[]{Spacing::compact, Spacing::normal, Spacing::roomy};

    // Multiple overlapping feedback lanes, an internal loop on a busy
    // node, unlabeled segments, and a long link through several layers.
    Graph g = fixture(8, {{0,0},{0,1},{0,2},{0,6},{0,7},{1,1},{1,2},{1,3},{1,4},
                          {2,1},{2,3},{2,5},{3,1},{3,3},{4,6},{5,6},{6,7},{7,7}});
    g.title = "Rehearsal — 音楽\nSecond movement with a heading long enough to wrap at fifty-two";
    const auto placed = layout(8, g.edges, 4, 0, {}, {{5,4}}, 3, true);
    check(!placed.reused.empty() && placed.paths[4].size() > 3, "missing long-route fixture");
    for (auto spacing : spacings) for (auto dir : directions) {
        Placement opts;
        opts.spacing = spacing;
        opts.port_gap = spacing == Spacing::compact ? 10 : spacing == Spacing::roomy ? 48 : 12;
        opts.comparison_height = dir == Direction::lr ? 52 : dir == Direction::bt ? 74 : 0;
        if (dir != Direction::tb) opts.viewport = Viewport{600, 1024};
        geometry(g, placed, dir, opts);
    }

    // Reused order on the second row leaves the first free to sift.
    g = fixture(13, {{0,8},{0,11},{0,12},{1,9},{1,12},{2,10},{2,11},
                     {3,12},{4,12},{5,12},{6,12},{7,12}});
    const auto sifted = layout(13, g.edges, 8, 0, {}, {{8,9,10,11,12}}, 2);
    check(!sifted.reused.empty() && sifted.sifting.moves, "missing sifted fixture");
    for (auto dir : directions) geometry(g, sifted, dir, {});

    // A title is always wrapped at 52 and cannot limit the candidate scan.
    g = fixture(1, {});
    g.nodes[0].label = "id";
    g.title = std::string(96, 'W');
    const auto single = layout(1, {}, 0);
    Placement opts;
    opts.wrap_columns = 8;
    int next = end;
    measure(g, single, Direction::lr, opts, next);
    check(next == end, "title affected a node and edge wrap probe");
    geometry(g, single, Direction::lr, opts);

    std::mt19937 gen(1490);
    for (int i = 0; i < 18; ++i) {
        const int n = 3 + static_cast<int>(gen() % 8);
        std::vector<Edge> arcs;
        for (int u = 0; u < n; ++u) for (int v = 0; v < n; ++v)
            if ((u <= v || i % 2) && gen() % 5 == 0) arcs.emplace_back(u, v);
        g = fixture(n, std::move(arcs));
        if (!(i % 4)) g.edge_labels.assign(g.edges.size(), "");
        if (i % 3 == 0) g.title = "合奏\tOverview\n🌍";
        const auto result = layout(n, g.edges, i % 4, 0, {}, {}, i % 5, i % 2);
        opts.spacing = spacings[i % 3];
        opts.port_gap = 10 + static_cast<int>(gen() % 39);
        geometry(g, result, directions[i % 4], opts);
    }
}

}  // namespace

int main() {
    breakpoints();
    text_cases();
    geometry_cases();
    std::cout << "Wrap probes passed at all 113 widths for Unicode, merged labels and 35 fixed layouts\n";
}
