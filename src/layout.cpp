#include "layout.hpp"
#include "cycle_span.hpp"
#include "ranking.hpp"
#include "fenwick.hpp"

#include <algorithm>
#include <cstdlib>
#include <functional>
#include <queue>
#include <set>
#include <stdexcept>
#include <string>

namespace rankline {
namespace {

using Rows = std::vector<std::vector<int>>;

}  // namespace

// Iterative Kosaraju keeps the graph depth off the process stack.
Components components(int n, const std::vector<Edge>& edges) {
    Components out;
    Rows next(n), prev(n);
    for (auto [u, v] : edges) {
        next[u].push_back(v);
        prev[v].push_back(u);
    }

    std::vector<bool> seen(n);
    std::vector<int> finished, stack;
    std::vector<std::size_t> cursor(n);
    for (int start = 0; start < n; ++start) {
        if (seen[start]) continue;
        stack.push_back(start);
        seen[start] = true;
        while (!stack.empty()) {
            int u = stack.back();
            if (cursor[u] == next[u].size()) {
                finished.push_back(u);
                stack.pop_back();
                continue;
            }
            int v = next[u][cursor[u]++];
            if (!seen[v]) {
                seen[v] = true;
                stack.push_back(v);
            }
        }
    }

    std::vector<int> root(n, -1);
    for (auto it = finished.rbegin(); it != finished.rend(); ++it) {
        int start = *it;
        if (root[start] != -1) continue;
        root[start] = start;
        stack.push_back(start);
        while (!stack.empty()) {
            int u = stack.back();
            stack.pop_back();
            for (int v : prev[u]) {
                if (root[v] != -1) continue;
                root[v] = start;
                stack.push_back(v);
            }
        }
    }

    // A scan in node order gives canonical component IDs and sorted members.
    std::vector<int> id(n, -1);
    for (int v = 0; v < n; ++v) {
        int& c = id[root[v]];
        if (c == -1) {
            c = static_cast<int>(out.components.size());
            out.components.emplace_back();
        }
        out.components[c].push_back(v);
        out.component_of.push_back(c);
    }
    return out;
}

namespace {

// Assign routing vertices in edge order, then rank order. Each belongs to
// exactly one path, so two long links never have to share a routing channel.
int expand(Layout& out, const std::vector<Edge>& edges, bool compact,
           const std::vector<Edge>& same_layer) {
    const auto depth = assign_ranks(out, edges, compact, same_layer);
    out.layers.resize(1 + *std::max_element(depth.begin(), depth.end()));
    for (std::size_t c = 0; c < depth.size(); ++c) {
        const auto& members = out.components[c];
        auto& row = out.layers[depth[c]];
        row.insert(row.end(), members.begin(), members.end());
    }

    const int n = static_cast<int>(out.component_of.size());
    int vertices = n;
    out.paths.reserve(edges.size());
    for (auto [u, v] : edges) {
        int start = depth[out.component_of[u]], end = depth[out.component_of[v]];
        if (vertices - n + (end - start - 1) > 150000) {
            throw std::runtime_error(std::string("layout exceeds 150000 routing vertices") +
                                     (compact ? " (try --reduce-transitive or split the graph)"
                                              : " (try --compact-ranks, --reduce-transitive or split the graph)"));
        }
        auto& path = out.paths.emplace_back();
        path.reserve(std::max(2, end - start + 1));
        path.push_back(u);
        for (int r = start + 1; r < end; ++r) {
            out.layers[r].push_back(vertices);
            path.push_back(vertices++);
        }
        path.push_back(v);
    }
    return vertices;
}

// Each boundary is a two-layer drawing. Query an entire source group before
// inserting it, then count strictly greater targets using a Fenwick tree.
// Common sources and common targets contribute no intersections.
std::uint64_t boundary(const std::vector<int>& sources, int width, const Rows& next,
                       const std::vector<int>& position, Frequencies& tree) {
    tree.reset(width);
    std::uint64_t total = 0;
    int emitted = 0;
    for (int u : sources) {
        for (int v : next[u]) total += emitted - tree.below(position[v] + 1);
        for (int v : next[u]) {
            tree.add(position[v]);
            ++emitted;
        }
    }
    return total;
}

std::uint64_t crossings(const Rows& rows, const Rows& next, const std::vector<int>& position) {
    Frequencies tree;
    std::uint64_t total = 0;
    for (std::size_t r = 1; r < rows.size(); ++r)
        total += boundary(rows[r - 1], static_cast<int>(rows[r].size()), next, position, tree);
    return total;
}

// A block is represented by its first vertex. The order of members inside a
// component is fixed. Outside edges still attach to their individual members.
class Ordering {
    struct Candidate {
        Rows layers;
        std::uint64_t crossings_after;
        bool optimal;
    };
    Layout& graph;
    Candidate best;
    Rows current, blocks;
    std::vector<bool> fixed;
    Rows next;        // Per-vertex outgoing segments for crossing counts.
    Rows up, down;    // Neighbor vertices grouped by block, retaining multiplicity.
    std::vector<int> pos;
    // Constraints attach to fixed blocks, independently of graph edges.
    struct Rule {
        std::vector<int> earlier, later;
        int priority = 0, pending = 0;
    };
    std::vector<Rule> rules;   // Empty for an unconstrained layout.

    int owner(int v) const {
        if (v >= static_cast<int>(graph.component_of.size())) return v;
        return graph.components[graph.component_of[v]].front();
    }

    void flatten(const std::vector<int>& order, std::vector<int>& row) const {
        row.clear();
        for (int b : order) {
            if (b >= static_cast<int>(graph.component_of.size())) {
                row.push_back(b);
            } else {
                const auto& members = graph.components[graph.component_of[b]];
                row.insert(row.end(), members.begin(), members.end());
            }
        }
    }

    void index(const std::vector<int>& row) {
        for (std::size_t i = 0; i < row.size(); ++i)
            pos[row[i]] = static_cast<int>(i);
    }

    void update(std::size_t r) {
        flatten(blocks[r], current[r]);
        index(current[r]);
    }

    // Kahn's algorithm with the proposed order as its stable priority.
    // When the order is already feasible this leaves every block in place.
    void legalize(std::vector<int>& order) {
        if (!constrained(order)) return;
        std::priority_queue<Edge, std::vector<Edge>, std::greater<Edge>> ready;
        for (int i = 0; i < static_cast<int>(order.size()); ++i) {
            const int v = order[i];
            auto& rule = rules[v];
            rule.priority = i;
            rule.pending = static_cast<int>(rule.earlier.size());
            if (!rule.pending) ready.emplace(i, v);
        }
        std::size_t used = 0;
        while (!ready.empty()) {
            const int v = ready.top().second;
            ready.pop();
            order[used++] = v;
            for (int w : rules[v].later)
                if (!--rules[w].pending) ready.emplace(rules[w].priority, w);
        }
        if (used != order.size()) throw std::runtime_error("cyclic --before constraints on one layer");
    }

    bool constrained(const std::vector<int>& order) const {
        return !rules.empty() && std::any_of(order.begin(), order.end(),
                                             [&](int v) { return !rules[v].later.empty(); });
    }

    static std::size_t factorial(std::size_t size, std::size_t cap) {
        std::size_t total = 1;
        for (std::size_t i = 2; i <= size; ++i) {
            if (total > cap / i) return cap + 1;
            total *= i;
        }
        return total;
    }

    // Traverse just the linear extensions, in numeric lexicographic order.
    // A rank may contain thousands of forced blocks. Keep the backtracking
    // stack on the heap and undo only changes to the current frontier.
    std::size_t extensions(const std::vector<int>& order, std::size_t cap,
                           Rows* emit = nullptr) {
        std::set<int> ready;
        for (int v : order) {
            rules[v].pending = static_cast<int>(rules[v].earlier.size());
            if (!rules[v].pending) ready.insert(v);
        }
        std::vector<int> path(order.size(), -1);
        std::size_t depth = 0, count = 0;
        for (;;) {
            if (depth == path.size()) {
                if (++count > cap) return cap + 1;
                if (emit) flatten(path, emit->emplace_back());
            } else {
                // Every permutation of the current frontier is a legal
                // prefix. A sparse rule on a wide rank fails here at once.
                if (!emit && path[depth] < 0 && factorial(ready.size(), cap) > cap)
                    return cap + 1;
                const auto candidate = ready.upper_bound(path[depth]);
                if (candidate != ready.end()) {
                    const int v = *candidate;
                    ready.erase(candidate);
                    path[depth++] = v;
                    for (int w : rules[v].later)
                        if (!--rules[w].pending) ready.insert(w);
                    if (depth < path.size()) path[depth] = -1;
                    continue;
                }
            }
            if (!depth) break;
            const int v = path[--depth];
            for (int w : rules[v].later)
                if (rules[w].pending++ == 0) ready.erase(w);
            ready.insert(v);
        }
        return count;
    }

    // Small partially ordered ranks often have many extensions sharing the
    // same suffix. Memoize those counts, saturating above the affordable cap.
    std::size_t order_count(const std::vector<int>& row, std::size_t cap) {
        std::vector<int> order;
        for (int v : row) if (owner(v) == v) order.push_back(v);
        const std::size_t n = order.size();
        if (!constrained(order)) return factorial(n, cap);
        if (n > 18) return extensions(order, cap);
        std::vector<unsigned> needs(n);
        for (std::size_t i = 0; i < n; ++i) rules[order[i]].priority = static_cast<int>(i);
        for (std::size_t i = 0; i < n; ++i)
            for (int v : rules[order[i]].earlier) needs[i] |= 1u << rules[v].priority;
        std::vector<std::size_t> memo(1u << n);
        memo[0] = 1;
        auto count = [&](auto&& self, unsigned remaining) -> std::size_t {
            auto& total = memo[remaining];
            if (total) return total;
            for (std::size_t i = 0; i < n; ++i) {
                const unsigned bit = 1u << i;
                if ((remaining & bit) && !(remaining & needs[i])) {
                    total += self(self, remaining ^ bit);
                    if (total > cap) return total = cap + 1;
                }
            }
            return total;
        };
        return count(count, (1u << n) - 1);
    }

    void constrain(const std::vector<Edge>& before) {
        if (before.empty()) return;
        const int n = static_cast<int>(graph.component_of.size());
        std::vector<int> rank(n);
        for (int r = 0; r < static_cast<int>(graph.layers.size()); ++r)
            for (int i = 0; i < int(graph.layers[r].size()); ++i) {
                const int v = graph.layers[r][i];
                if (v < n) { rank[v] = r; pos[v] = i; }
            }
        graph.precedence = before;
        auto& edges = graph.precedence;
        std::sort(edges.begin(), edges.end());
        edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
        rules.resize(pos.size());
        for (auto [a, b] : edges) {
            if (a < 0 || b < 0 || a >= n || b >= n) throw std::runtime_error("unknown --before node");
            if (a == b) throw std::runtime_error("--before requires two distinct nodes");
            if (rank[a] != rank[b]) throw std::runtime_error("--before nodes must share a layer");
            const int u = owner(a), v = owner(b);
            if (u == v) {
                if (pos[a] > pos[b]) throw std::runtime_error("--before conflicts with fixed SCC member order");
            } else {
                rules[u].later.push_back(v);
            }
        }
        // Several different member pairs may impose the same block rule.
        for (int v = 0; v < n; ++v) {
            auto& row = rules[v].later;
            std::sort(row.begin(), row.end());
            row.erase(std::unique(row.begin(), row.end()), row.end());
            for (int w : row) rules[w].earlier.push_back(v);
        }
        for (auto& row : graph.layers) {
            std::vector<int> order;
            for (int v : row) if (owner(v) == v) order.push_back(v);
            legalize(order);
            flatten(order, row);
        }
        graph.initial_layers = graph.layers;
    }

    bool direct_rule(int a, int b) const {
        return !rules.empty() && std::binary_search(rules[a].later.begin(), rules[a].later.end(), b);
    }

    // A legal order is unique exactly when each adjacent block pair is
    // constrained. Any missing rule allows that pair to swap. A longer path
    // between neighbors would need another block strictly between them.
    bool fixed_order(const std::vector<int>& row) const {
        int previous = -1;
        for (int v : row) {
            if (owner(v) != v) continue;
            if (previous >= 0 && !direct_rule(previous, v)) return false;
            previous = v;
        }
        return true;
    }

    // Exact rational keys fit in 64 bits under the input and expansion limits.
    // A block with no neighbors on the reference side keeps its slot.
    void barycenters(std::size_t r, const Rows& neighbors) {
        struct Key { int id; std::int64_t sum, degree; };
        std::vector<Key> keys;
        keys.reserve(blocks[r].size());
        for (int b : blocks[r]) {
            if (neighbors[b].empty()) continue;
            std::int64_t sum = 0;
            for (int v : neighbors[b]) sum += pos[v];
            keys.push_back({b, sum, static_cast<std::int64_t>(neighbors[b].size())});
        }
        std::sort(keys.begin(), keys.end(), [&](const Key& a, const Key& b) {
            auto left = a.sum * b.degree, right = b.sum * a.degree;
            return left == right ? pos[a.id] < pos[b.id] : left < right;
        });
        std::size_t i = 0;
        for (int& b : blocks[r])
            if (!neighbors[b].empty()) b = keys[i++].id;
        legalize(blocks[r]);
        update(r);
    }

    // Score(A,B) - Score(B,A) on one side. Only pairs touching both blocks
    // can change. Search the larger list so a traveling hub cannot force a
    // quadratic scan. Equal opposite endpoints are excluded from both scores.
    std::int64_t gain(const std::vector<int>& a, const std::vector<int>& b) const {
        if (a.size() > b.size()) return -gain(b, a);
        std::int64_t delta = 0;
        for (int v : a) {
            auto range = std::equal_range(b.begin(), b.end(), v,
                                         [&](int i, int j) { return pos[i] < pos[j]; });
            delta += (range.first - b.begin()) - (b.end() - range.second);
        }
        return delta;
    }

    void sort_neighbors(const std::vector<int>& order) {
        auto less = [&](int i, int j) { return pos[i] < pos[j]; };
        for (int b : order) {
            std::sort(up[b].begin(), up[b].end(), less);
            std::sort(down[b].begin(), down[b].end(), less);
        }
    }

    void transpose(std::size_t r, bool forward) {
        auto& order = blocks[r];
        sort_neighbors(order);
        for (std::size_t step = 1; step < order.size(); ++step) {
            std::size_t i = forward ? step : order.size() - step;
            int& a = order[i - 1];
            int& b = order[i];
            // Adjacent blocks cannot be linked through an intermediate
            // block in a legal order. Only a direct rule can forbid a swap.
            if (direct_rule(a, b)) continue;
            if (gain(up[a], up[b]) + gain(down[a], down[b]) > 0) std::swap(a, b);
        }
        update(r);
    }

    void sweep(bool forward) {
        for (std::size_t i = 0; i < blocks.size(); ++i) {
            std::size_t r = forward ? i : blocks.size() - 1 - i;
            if (!fixed[r]) barycenters(r, forward ? up : down);
        }
        for (std::size_t i = 0; i < blocks.size(); ++i) {
            std::size_t r = forward ? i : blocks.size() - 1 - i;
            if (!fixed[r]) transpose(r, forward);
        }
        auto score = crossings(current, next, pos);
        if (score < best.crossings_after) {
            best.crossings_after = score;
            best.layers = current;
        }
    }

    // Charge only feasible orders. For the first layer, use the first
    // boundary and at least one successor order as a lower bound on work.
    std::size_t exact_cost(const Rows& rows, std::size_t limit) {
        if (rows.size() < 2) return 0;
        constexpr auto oversized = maximum_exact_budget + 1;
        std::size_t remaining = limit, previous = 1;
        for (std::size_t r = 0; r < rows.size(); ++r) {
            const auto a = r ? r - 1 : 0;
            auto weight = rows[a].size() + rows[a + 1].size();
            for (int u : rows[a]) weight += next[u].size();
            if (previous > remaining / weight) return oversized;
            const auto factor = previous * weight;
            const auto cap = remaining / factor;
            const auto count = order_count(rows[r], cap);
            if (count > cap) return oversized;
            if (r) remaining -= factor * count;
            previous = count;
        }
        return limit - remaining;
    }

    // A boundary depends only on its two orders. Dynamic programming over
    // consecutive orders finds the exact minimum without enumerating the
    // Cartesian product across all layers. Retain the heuristic on ties.
    void exact() {
        std::vector<Rows> states(blocks.size());
        for (std::size_t r = 0; r < blocks.size(); ++r) {
            auto order = blocks[r];
            if (constrained(order)) {
                const auto count = extensions(order, maximum_exact_budget, &states[r]);
                if (!count || count > maximum_exact_budget)
                    throw std::logic_error("inconsistent feasible order count");
                continue;
            }
            std::sort(order.begin(), order.end());
            do {
                flatten(order, states[r].emplace_back());
            } while (std::next_permutation(order.begin(), order.end()));
        }

        std::vector<std::vector<std::size_t>> parent(states.size());
        std::vector<std::uint64_t> cost(states.front().size());
        Frequencies tree;
        for (std::size_t r = 1; r < states.size(); ++r) {
            std::vector<std::uint64_t> updated(states[r].size());
            parent[r].resize(states[r].size());
            for (std::size_t j = 0; j < states[r].size(); ++j) {
                index(states[r][j]);
                int width = static_cast<int>(states[r][j].size());
                for (std::size_t i = 0; i < cost.size(); ++i) {
                    auto score = cost[i] + boundary(states[r - 1][i], width, next, pos, tree);
                    if (i == 0 || score < updated[j]) {
                        updated[j] = score;
                        parent[r][j] = i;
                    }
                }
            }
            cost.swap(updated);
        }
        auto minimum = std::min_element(cost.begin(), cost.end());
        if (*minimum < best.crossings_after) {
            best.crossings_after = *minimum;
            std::size_t state = static_cast<std::size_t>(minimum - cost.begin());
            for (std::size_t r = states.size(); r-- > 0;) {
                best.layers[r] = std::move(states[r][state]);
                if (r) state = parent[r][state];
            }
        }
        best.optimal = true;
    }

    bool rebuild() {
        blocks.clear();
        blocks.resize(current.size());
        fixed.resize(current.size());
        bool has_cut = false;
        for (std::size_t r = 0; r < current.size(); ++r) {
            index(current[r]);
            for (int v : current[r])
                if (owner(v) == v) blocks[r].push_back(v);
            fixed[r] = fixed_order(current[r]);
            if (r && r + 1 < current.size() && fixed[r]) has_cut = true;
        }
        return has_cut;
    }

    Candidate optimize(const Rows& initial, int passes, std::size_t& budget,
                       std::uint64_t* baseline = nullptr, std::size_t estimate = 0) {
        current = initial;
        const bool has_cut = rebuild();
        const auto score = crossings(current, next, pos);
        if (baseline) *baseline = score;
        best = {initial, score, score == 0};
        if (!passes || !score) return std::move(best);
        // Reserve by structure before sweeping. Changing the pass count
        // cannot divert a later part's exact budget to an earlier part.
        // Prefer independent sections even with a large budget. This skips
        // the factorial cost of any section already clear in canonical order.
        const auto cost = has_cut ? maximum_exact_budget + 1
                                  : estimate ? estimate : exact_cost(initial, budget);
        const bool use_exact = cost <= budget;
        if (use_exact) {
            budget -= cost;
            graph.search.reserved += cost;
        }
        Rows previous;
        for (int pass = 0; pass < passes && best.crossings_after; ++pass) {
            previous = blocks;
            sweep(true);
            if (!best.crossings_after) break;
            sweep(false);
            if (blocks == previous) break;
        }
        best.optimal = best.crossings_after == 0;
        if (!best.optimal && use_exact) {
            exact();
            graph.search.work += cost;
            ++graph.search.exact_runs;
        }
        return std::move(best);
    }

    struct Part {
        std::size_t offset = 0;  // Global rank of the first occupied row
        Rows rows;
    };

    // Traverse the expanded graph without edge directions, contracting each
    // SCC to its fixed-order block. Every routing vertex lies on a path from
    // a real vertex. Starting at real IDs gives a canonical part order.
    std::vector<Part> partition() const {
        std::vector<int> part(pos.size(), -1), stack;
        int count = 0;
        for (int u = 0; u < static_cast<int>(graph.component_of.size()); ++u) {
            if (owner(u) != u || part[u] != -1) continue;
            part[u] = count;
            stack.push_back(u);
            while (!stack.empty()) {
                const int b = stack.back();
                stack.pop_back();
                const auto visit = [&](const std::vector<int>& neighbors) {
                    for (int neighbor : neighbors) {
                        int v = owner(neighbor);
                        if (part[v] != -1) continue;
                        part[v] = count;
                        stack.push_back(v);
                    }
                };
                visit(up[b]);
                visit(down[b]);
                // Independent orders cannot be joined if a requested rule
                // connects two otherwise separate weak components.
                if (!rules.empty()) {
                    visit(rules[b].earlier);
                    visit(rules[b].later);
                }
            }
            ++count;
        }
        if (count == 1) return {};
        std::vector<Part> pieces(count);
        for (std::size_t r = 0; r < graph.layers.size(); ++r) {
            for (int v : graph.layers[r]) {
                auto& piece = pieces.at(part[owner(v)]);
                // Rank constraints may lift an entire part. Routing vertices
                // fill every intervening rank, so store only occupied rows.
                if (piece.rows.empty()) piece.offset = r;
                const auto local = r - piece.offset;
                if (local > piece.rows.size()) throw std::logic_error("noncontiguous component ranks");
                if (local == piece.rows.size()) piece.rows.emplace_back();
                piece.rows[local].push_back(v);
            }
        }
        return pieces;
    }

    struct Section {
        std::size_t first;  // Global rank, including the part offset
        bool shared_first;
        Rows rows;
    };

    // A rank with a unique block order is a common boundary. Recheck
    // fixedness for each projected component, where other free blocks
    // can disappear. A free routing vertex still prevents a cut.
    void split(const Rows& rows, std::size_t offset, std::vector<Section>& tasks,
               bool connected) const {
        std::size_t first = 0;
        const auto append = [&](std::size_t end) {
            // Only an earlier section of this same part shares the boundary.
            tasks.push_back({offset + first, first != 0,
                             Rows(rows.begin() + first, rows.begin() + end)});
        };
        for (std::size_t r = 1; r + 1 < rows.size(); ++r) {
            if (!fixed_order(rows[r])) continue;
            append(r + 1);
            first = r;
        }
        // Do not repeat the whole-graph heuristic when no cut was possible.
        if (first || !connected) append(rows.size());
    }

    void independent(Candidate& global, int passes, std::size_t& budget) {
        std::vector<Section> tasks;
        {
            const auto pieces = partition();
            graph.search.parts = static_cast<int>(pieces.size());
            if (pieces.empty()) {
                split(graph.layers, 0, tasks, true);
            } else {
                for (const auto& piece : pieces) split(piece.rows, piece.offset, tasks, false);
            }
            if (tasks.empty()) return;
            if (tasks.size() > pieces.size()) graph.search.sections = static_cast<int>(tasks.size());
        }

        // Reserve cheaper problems first. Equal costs use weak component
        // and then starting rank. A higher budget only extends the set of
        // affordable searches, regardless of the number of heuristic passes.
        std::vector<std::pair<std::size_t, std::size_t>> priorities;
        for (std::size_t i = 0; i < tasks.size(); ++i)
            priorities.emplace_back(exact_cost(tasks[i].rows, budget), i);
        std::sort(priorities.begin(), priorities.end());
        Candidate joined{Rows(graph.layers.size()), 0, true};
        for (const auto& priority : priorities) {
            auto& rows = tasks[priority.second].rows;
            auto local = optimize(rows, passes, budget, nullptr, priority.first);
            joined.crossings_after += local.crossings_after;
            joined.optimal = joined.optimal && local.optimal;
            rows = std::move(local.layers);
        }

        // Concatenating weak components in a common order avoids crossings
        // between them. Sections agree on every overlapping fixed rank, so
        // its vertices appear once. The sum of independent minima is both a
        // lower bound under projection and attainable by this construction.
        for (const auto& task : tasks) {
            for (std::size_t r = task.shared_first ? 1 : 0; r < task.rows.size(); ++r) {
                auto& dst = joined.layers[task.first + r];
                dst.insert(dst.end(), task.rows[r].begin(), task.rows[r].end());
            }
        }
        for (std::size_t r = 0; r < joined.layers.size(); ++r)
            if (joined.layers[r].size() != graph.layers[r].size())
                throw std::logic_error("independent ordering changed rank size");
        if (joined.crossings_after < global.crossings_after) global = std::move(joined);
        else if (joined.crossings_after == global.crossings_after) global.optimal = joined.optimal;
    }

    // Try moving each block once in the row's starting order. Positions of
    // opposite endpoints stay fixed throughout the row, so the gain from
    // crossing several neighbors is the signed sum of pairwise gains.
    std::uint64_t sift_row(std::size_t r, std::vector<int>& slot) {
        if (fixed[r]) return 0;
        auto& stats = graph.sifting;
        auto& order = blocks[r];
        const auto visit = order;
        const int width = static_cast<int>(order.size());
        for (int i = 0; i < width; ++i) slot[order[i]] = i;
        sort_neighbors(order);
        std::uint64_t saved = 0;
        for (int v : visit) {
            const int start = slot[v];
            int shift = 0;
            std::int64_t best_gain = 0;
            for (int step : {-1, 1}) {
                std::int64_t total = 0;
                for (int d = 1; d <= stats.radius; ++d) {
                    const int dest = start + step * d;
                    if (dest < 0 || dest >= width) break;
                    const int a = step < 0 ? order[dest] : v;
                    const int b = step < 0 ? v : order[dest];
                    if (direct_rule(a, b)) break;
                    ++stats.trials;
                    total += gain(up[a], up[b]) + gain(down[a], down[b]);
                    // Prefer a shorter insertion on a positive tie, then left.
                    if (total > best_gain || (total == best_gain && d < std::abs(shift))) {
                        best_gain = total;
                        shift = step * d;
                    }
                }
            }
            if (!shift) continue;
            const int end = start + shift, step = shift < 0 ? -1 : 1;
            for (int i = start; i != end; i += step) {
                order[i] = order[i + step];
                slot[order[i]] = i;
            }
            order[end] = v;
            slot[v] = end;
            ++stats.moves;
            saved += static_cast<std::uint64_t>(best_gain);
        }
        update(r);
        return saved;
    }

    // Break a local minimum by changing the starting block order. An
    // SCC always stays intact. Stable topological repair restores all rules
    // before we measure a start, including those from a saved drawing.
    void perturb(int start) {
        for (std::size_t r = 0; r < blocks.size(); ++r) {
            if (fixed[r]) continue;
            if ((start == 5 && r % 2) || (start == 6 && !(r % 2))) continue;
            auto& row = blocks[r];
            const std::size_t width = start <= 4 ? row.size() : start <= 6 ? 2 : start - 4;
            for (std::size_t i = 0; i < row.size(); i += width)
                std::reverse(row.begin() + i, row.begin() + std::min(i + width, row.size()));
            legalize(row);
            update(r);
        }
    }

    void sift(Candidate& global) {
        auto& stats = graph.sifting;
        std::vector<int> slot(pos.size());
        for (int start = 1; start <= stats.starts && !global.optimal; ++start) {
            // The first start cannot lose. Later starts work on a copy so
            // rejected candidates leave the incumbent and its tie order intact.
            if (start == 1) current = std::move(global.layers);
            else if (start <= 3) current = graph.layers;
            else current = global.layers;
            rebuild();
            if (start >= 3) perturb(start);
            const auto prior = start == 1 ? global.crossings_after :
                               start == 2 ? graph.crossings_before : crossings(current, next, pos);
            const auto trials = stats.trials, moves = stats.moves;
            std::uint64_t saved = 0;
            for (std::size_t r = 0; r < current.size(); ++r) saved += sift_row(r, slot);
            for (std::size_t r = current.size(); r-- > 0;) saved += sift_row(r, slot);
            const auto score = crossings(current, next, pos);
            if (score > prior || prior - score != saved)
                throw std::logic_error("inconsistent crossing count after block insertion");
            if (stats.starts > 1)
                stats.runs.push_back({prior, score, stats.trials - trials, stats.moves - moves});
            if (start == 1 || score < global.crossings_after) {
                global = {std::move(current), score, score == 0};
                stats.winner = start;
            }
        }
    }

public:
    Ordering(Layout& layout, int vertices)
        : graph(layout), next(vertices), up(vertices), down(vertices), pos(vertices) {
        for (const auto& path : graph.paths) {
            if (owner(path.front()) == owner(path.back())) continue;
            for (std::size_t i = 1; i < path.size(); ++i) {
                int u = path[i - 1], v = path[i];
                next[u].push_back(v);
                down[owner(u)].push_back(v);
                up[owner(v)].push_back(u);
            }
        }
    }

    void reduce(int passes, const std::vector<Edge>& before) {
        constrain(before);
        auto budget = graph.search.budget;
        auto global = optimize(graph.layers, passes, budget, &graph.crossings_before);
        if (passes && !global.optimal) independent(global, passes, budget);
        graph.sifting.crossings_before = global.crossings_after;
        if (passes > 0 && graph.sifting.radius && !global.optimal) sift(global);
        graph.layers = std::move(global.layers);
        graph.crossings_after = global.crossings_after;
        graph.optimal = global.optimal;
    }
};

// Project each saved chain onto each current rank. Nodes that move to a
// different rank don't break the order of the nodes left on either side.
std::vector<Edge> project(const Layout& result, const Rows& chains) {
    const int n = static_cast<int>(result.component_of.size());
    std::vector<int> rank(n), last(result.layers.size(), -1);
    for (int r = 0; r < static_cast<int>(result.layers.size()); ++r)
        for (int v : result.layers[r]) if (v < n) rank[v] = r;
    std::vector<Edge> pairs;
    for (const auto& chain : chains) {
        for (int v : chain) {
            if (v < 0 || v >= n) throw std::invalid_argument("unknown saved node index");
            int& prior = last[rank[v]];
            if (prior >= 0) pairs.emplace_back(prior, v);
            prior = v;
        }
        for (int v : chain) last[rank[v]] = -1;
    }
    std::sort(pairs.begin(), pairs.end());
    return pairs;
}

}  // namespace

Layout layout(int node_count, const std::vector<Edge>& edges, int passes, std::size_t budget,
              const std::vector<Edge>& before, const Rows& saved, int sift_radius, bool compact,
              const std::vector<Edge>& same_layer, int sift_starts, bool shorten_cycles) {
    if (sift_starts < 1 || sift_starts > maximum_sift_starts || (sift_starts > 1 && !sift_radius))
        throw std::invalid_argument("sift starts must be 1..8 with a positive radius for extra starts");
    if (budget > maximum_exact_budget) throw std::invalid_argument("exact search budget too large");
    if (sift_radius < 0 || sift_radius > maximum_sift_radius)
        throw std::invalid_argument("sift radius must be between 0 and 24");
    Layout result(components(node_count, edges));
    result.sifting.radius = sift_radius;
    result.sifting.starts = sift_starts;
    result.search.budget = budget;
    const int vertices = expand(result, edges, compact, same_layer);
    std::vector<Edge> combined;
    if (!saved.empty()) {
        result.reused = project(result, saved);
        combined = before;
        combined.insert(combined.end(), result.reused.begin(), result.reused.end());
    }
    const auto& rules = saved.empty() ? before : combined;
    if (shorten_cycles) {
        // Project saved rules before changing members. The rank of each
        // block stays fixed, as do all virtual vertex IDs and edge paths.
        result.cycle_span = compact_cycles(result, edges, rules);
        for (auto& row : result.layers) {
            for (std::size_t i = 0; i < row.size() && row[i] < node_count;) {
                const auto& block = result.components[result.component_of[row[i]]];
                std::copy(block.begin(), block.end(), row.begin() + i);
                i += block.size();
            }
        }
    }
    Ordering order(result, vertices);
    order.reduce(passes, rules);
    return result;
}

}  // namespace rankline
