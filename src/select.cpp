#include "select.hpp"

#include "compare.hpp"

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <functional>
#include <numeric>
#include <queue>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <utility>

namespace rankline {

int node_index(const Graph& graph, const std::string& id) {
    auto it = std::lower_bound(graph.nodes.begin(), graph.nodes.end(), id,
                               [](const Node& node, const std::string& key) {
                                   return node.id < key;
                               });
    if (it == graph.nodes.end() || it->id != id)
        throw std::runtime_error("unknown node ID '" + id + "'");
    return static_cast<int>(it - graph.nodes.begin());
}

namespace {

using Rows = std::vector<std::vector<int>>;

struct Search {
    std::vector<int> depth, order;
};

Search breadth_first(const Rows& next, std::vector<int> starts, int limit) {
    Search result;
    result.depth.assign(next.size(), -1);
    result.order = std::move(starts);
    for (int start : result.order) result.depth[start] = 0;
    for (std::size_t i = 0; i < result.order.size(); ++i) {
        int u = result.order[i];
        if (result.depth[u] == limit) break;
        for (int v : next[u]) {
            if (result.depth[v] >= 0) continue;
            result.depth[v] = result.depth[u] + 1;
            result.order.push_back(v);
        }
    }
    return result;
}

// Counts need only addition. Little-endian base 10^9 limbs fit two summands
// and an incoming carry in a single uint32_t. An empty vector denotes zero.
using Count = std::vector<std::uint32_t>;

void add(Count& total, const Count& amount) {
    constexpr std::uint32_t base = 1000000000;
    if (total.size() < amount.size()) total.resize(amount.size());
    std::uint32_t carry = 0;
    for (std::size_t i = 0; i < total.size(); ++i) {
        auto sum = total[i] + carry;
        if (i < amount.size()) sum += amount[i];
        total[i] = sum % base;
        carry = sum / base;
    }
    if (carry) total.push_back(carry);
}

std::string decimal(const Count& value) {
    if (value.empty()) return "0";
    std::string text = std::to_string(value.back());
    for (std::size_t i = value.size() - 1; i > 0; --i) {
        auto part = std::to_string(value[i - 1]);
        text.append(9 - part.size(), '0');
        text += part;
    }
    return text;
}

// Every shortest path advances one BFS level per edge. Process levels in
// reverse to keep only those vertices that can finish at the target along
// such edges. Each suffix count is finalized before its predecessors use it.
std::vector<bool> routes(const Rows& next, const Search& search, int start,
                         int target, Selection& selection) {
    if (search.depth[target] == -1) {
        throw std::runtime_error("no directed path from '" + selection.start +
                                 "' to '" + selection.target + "'");
    }
    std::vector<bool> keep(next.size());
    std::vector<Count> ways(next.size());
    keep[target] = true;
    ways[target] = {1};
    for (auto it = search.order.rbegin(); it != search.order.rend(); ++it) {
        int u = *it;
        if (search.depth[u] >= search.depth[target]) continue;
        for (int v : next[u]) {
            if (keep[v] && search.depth[v] == search.depth[u] + 1) {
                keep[u] = true;
                add(ways[u], ways[v]);
            }
        }
    }
    selection.distance = search.depth[target];
    selection.shortest_paths = decimal(ways[start]);
    return keep;
}

// A stable pass over each original array preserves canonical order and labels.
template<class KeepEdge>
void project(Graph& graph, const std::vector<bool>& keep, KeepEdge keep_edge) {
    Graph result;
    result.title = std::move(graph.title);
    result.direction = graph.direction;
    std::vector<int> index(graph.nodes.size(), -1);
    for (std::size_t v = 0; v < graph.nodes.size(); ++v) {
        if (!keep[v]) continue;
        index[v] = static_cast<int>(result.nodes.size());
        result.nodes.push_back(std::move(graph.nodes[v]));
    }
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        auto [u, v] = graph.edges[i];
        if (!keep[u] || !keep[v] || !keep_edge(u, v, i)) continue;
        result.edges.emplace_back(index[u], index[v]);
        result.edge_labels.push_back(std::move(graph.edge_labels.at(i)));
    }
    graph = std::move(result);
}

// Each eligible edge has its own witness walk. Shortest prefix and suffix
// distances give the least cost of such a walk even if they share a node.
// Concatenating eligible edges need not stay under the allowance.
template<class Distance, class StepCost>
void project_corridor(Graph& graph, const std::vector<Distance>& forward,
                      const std::vector<Distance>& back, Selection& selection, StepCost cost) {
    const auto extra = [&](int u, int v, std::int64_t step) -> std::int64_t {
        if (forward[u] < 0 || back[v] < 0) return -1;
        // Each distance is realized by a simple path, so the witness costs
        // at most (2n - 1) * 10^9. Subtract first for UINT64_MAX allowances.
        return forward[u] + step + back[v] - selection.distance;
    };
    auto* info = selection.explain_corridor ? &selection.analysis.emplace() : nullptr;
    const auto eligible = [&](std::int64_t amount) {
        if (amount < 0) return false;
        if (!selection.detour || static_cast<std::uint64_t>(amount) <= *selection.detour) return true;
        if (info && (info->next_detour < 0 || amount < info->next_detour)) info->next_detour = amount;
        return false;
    };

    std::vector<bool> keep(graph.nodes.size());
    if (info) info->nodes.reserve(graph.nodes.size());
    for (int u = 0; u < selection.original_nodes; ++u) {
        const auto amount = extra(u, u, 0);
        keep[u] = eligible(amount);
        if (info)
            info->nodes.push_back({graph.nodes[u].id, forward[u], back[u], amount, -1, -1, keep[u]});
    }
    if (info) {
        // One prefix tree and one suffix tree support every possible witness,
        // including links that miss the current cutoff. Costs are positive,
        // so following either parent index strictly decreases its distance.
        info->edges.reserve(graph.edges.size());
        for (std::size_t i = 0; i < graph.edges.size(); ++i) {
            const auto [u, v] = graph.edges[i];
            const int step = cost(i);
            const auto amount = extra(u, v, step);
            info->edges.push_back({u, v, step, amount, eligible(amount)});
            auto& prev = info->nodes[v].previous;
            auto& next = info->nodes[u].next;
            if (forward[u] >= 0 && forward[u] + step == forward[v] && (prev < 0 || u < prev)) prev = u;
            if (back[v] >= 0 && step + back[v] == back[u] && (next < 0 || v < next)) next = v;
        }
    }
    project(graph, keep, [&](int u, int v, std::size_t i) {
        return info ? info->edges[i].selected : eligible(extra(u, v, cost(i)));
    });
}

void corridor(Graph& graph, int target, const Search& forward, Selection& selection) {
    Rows reverse(graph.nodes.size());
    for (const auto& [u, v] : graph.edges) reverse[v].push_back(u);
    const auto back = breadth_first(reverse, {target}, selection.original_nodes);
    project_corridor(graph, forward.depth, back.depth, selection, [](std::size_t) { return 1; });
}

int edge_cost(const Graph& graph, std::size_t edge) {
    const auto& label = graph.edge_labels.at(edge);
    if (label.empty()) return 1;
    unsigned value = 0;
    const char* end = label.data() + label.size();
    const auto parsed = std::from_chars(label.data(), end, value);
    if (parsed.ec == std::errc{} && parsed.ptr == end && value >= 1 && value <= 1000000000)
        return static_cast<int>(value);

    const auto [u, v] = graph.edges[edge];
    throw std::runtime_error("invalid --weighted cost on edge '" + graph.nodes[u].id + "' -> '" +
                             graph.nodes[v].id + "' (expected ASCII digits in 1..1000000000)");
}

// Both directions share the same Dijkstra implementation. A shortest-only
// query can stop at the target. A corridor may have eligible links beyond it.
template<class Neighbors>
std::vector<std::int64_t> distances(std::size_t n, int start, int stop,
                                    Neighbors neighbors, std::vector<int>* order = nullptr) {
    using Entry = std::pair<std::int64_t, int>;
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> pending;
    std::vector<std::int64_t> distance(n, -1);
    distance[start] = 0;
    pending.emplace(0, start);
    while (!pending.empty()) {
        const auto d = pending.top().first;
        const int u = pending.top().second;
        pending.pop();
        if (d != distance[u]) continue;
        if (u == stop) break;
        if (order) order->push_back(u);
        neighbors(u, [&](int v, int cost) {
            const auto candidate = d + cost;
            if (distance[v] >= 0 && distance[v] <= candidate) return;
            distance[v] = candidate;
            pending.emplace(candidate, v);
        });
    }
    return distance;
}

void weighted_routes(Graph& graph, int start, int target, Selection& selection) {
    // Canonical edges are grouped by source. Validate even unreachable
    // links before searching, including when the route has zero hops.
    const auto n = graph.nodes.size();
    std::vector<std::size_t> offset(n + 1);
    std::vector<int> cost(graph.edges.size());
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        ++offset[graph.edges[i].first + 1];
        cost[i] = edge_cost(graph, i);
    }
    std::partial_sum(offset.begin(), offset.end(), offset.begin());

    const bool expand = selection.mode == Mode::corridor && (selection.detour != 0 || selection.explain_corridor);
    std::vector<int> order;
    const auto distance = distances(n, start, expand ? -1 : target,
        [&](int u, const auto& relax) {
            for (auto i = offset[u]; i < offset[u + 1]; ++i)
                relax(graph.edges[i].second, cost[i]);
        }, &order);
    if (distance[target] < 0)
        throw std::runtime_error("no directed path from '" + selection.start +
                                 "' to '" + selection.target + "'");

    // Positive costs make every tight step strictly increase distance.
    // All predecessors on a cheapest route were settled before the target,
    // so each successor's suffix count and hop range are final here.
    std::vector<Count> ways(n);
    std::vector<int> low(n, static_cast<int>(n)), high(n, -1);
    std::vector<bool> keep(n), links(graph.edges.size());
    ways[target] = {1};
    low[target] = high[target] = 0;
    keep[target] = true;
    for (auto it = order.rbegin(); it != order.rend(); ++it) {
        const int u = *it;
        if (distance[u] >= distance[target]) continue;
        for (auto i = offset[u]; i < offset[u + 1]; ++i) {
            const int v = graph.edges[i].second;
            if (!keep[v] || distance[u] + cost[i] != distance[v]) continue;
            keep[u] = true;
            links[i] = true;
            add(ways[u], ways[v]);
            low[u] = std::min(low[u], low[v] + 1);
            high[u] = std::max(high[u], high[v] + 1);
        }
    }
    selection.distance = distance[target];
    selection.shortest_paths = decimal(ways[start]);
    selection.min_hops = low[start];
    selection.max_hops = high[start];
    if (expand) {
        Rows incoming(n);
        for (std::size_t i = 0; i < graph.edges.size(); ++i)
            incoming[graph.edges[i].second].push_back(static_cast<int>(i));
        const auto back = distances(n, target, -1, [&](int v, const auto& relax) {
            for (int i : incoming[v]) relax(graph.edges[i].first, cost[i]);
        });
        project_corridor(graph, distance, back, selection, [&](std::size_t i) { return cost[i]; });
        return;
    }
    project(graph, keep, [&](int, int, std::size_t i) { return links[i]; });
}

void longest(Graph& graph, Selection& selection) {
    const auto scc = components(static_cast<int>(graph.nodes.size()), graph.edges);
    const auto& group = scc.component_of;
    const int size = static_cast<int>(scc.components.size());
    // Distinct original endpoints can realize the same component transition.
    // Count each sequence of components once but retain every matching edge.
    Rows next(size);
    for (auto [u, v] : graph.edges)
        if (group[u] != group[v]) next[group[u]].push_back(group[v]);
    std::vector<int> indegree(size), order, depth(size);
    for (auto& row : next) {
        std::sort(row.begin(), row.end());
        row.erase(std::unique(row.begin(), row.end()), row.end());
        for (int b : row) ++indegree[b];
    }
    for (int a = 0; a < size; ++a)
        if (!indegree[a]) order.push_back(a);
    for (std::size_t i = 0; i < order.size(); ++i) {
        int a = order[i];
        for (int b : next[a]) {
            depth[b] = std::max(depth[b], depth[a] + 1);
            if (--indegree[b] == 0) order.push_back(b);
        }
    }

    // A maximal-length chain must advance by one level at every step.
    // Count suffixes that end on the deepest rank, then sum over all roots.
    selection.distance = *std::max_element(depth.begin(), depth.end());
    std::vector<Count> ways(size);
    Count total;
    for (auto it = order.rbegin(); it != order.rend(); ++it) {
        int a = *it;
        if (depth[a] == selection.distance) ways[a] = {1};
        for (int b : next[a])
            if (depth[b] == depth[a] + 1 && !ways[b].empty()) add(ways[a], ways[b]);
        if (depth[a] == 0) add(total, ways[a]);
    }
    selection.longest_paths = decimal(total);
    std::vector<bool> keep(graph.nodes.size());
    for (std::size_t v = 0; v < keep.size(); ++v) keep[v] = !ways[group[v]].empty();
    project(graph, keep, [&](int u, int v, std::size_t) {
        return group[u] == group[v] || depth[group[v]] == depth[group[u]] + 1;
    });
}

}  // namespace

CorridorWitness corridor_witness(const CorridorAnalysis& info, const std::string& from,
                                 const std::optional<std::string>& to) {
    const auto index = [&](const std::string& id) {
        const auto it = std::lower_bound(info.nodes.begin(), info.nodes.end(), id,
            [](const CorridorNode& node, const std::string& key) { return node.id < key; });
        if (it == info.nodes.end() || it->id != id)
            throw std::runtime_error("unknown corridor node ID '" + id + "'");
        return static_cast<int>(it - info.nodes.begin());
    };
    const int u = index(from), v = to ? index(*to) : u;
    CorridorWitness result;
    int step = 0;
    if (to) {
        const auto it = std::lower_bound(info.edges.begin(), info.edges.end(), Edge{u, v},
            [](const CorridorEdge& edge, Edge key) { return Edge{edge.from, edge.to} < key; });
        if (it == info.edges.end() || it->from != u || it->to != v)
            throw std::runtime_error("unknown corridor edge '" + from + "' -> '" + *to + "'");
        result.extra = it->extra;
        result.selected = it->selected;
        step = it->cost;
    } else {
        result.extra = info.nodes[u].extra;
        result.selected = info.nodes[u].selected;
    }
    if (result.extra < 0) return result;
    result.cost = info.nodes[u].from_start + step + info.nodes[v].to_target;

    // Each tree path is simple. A witness can revisit the same stop across
    // the two halves, and a requested loop must contribute two copies.
    for (int x = u; x >= 0; x = info.nodes.at(x).previous) {
        if (result.walk.size() >= info.nodes.size()) throw std::logic_error("cyclic corridor prefix");
        result.walk.push_back(x);
    }
    std::reverse(result.walk.begin(), result.walk.end());
    const auto prefix = result.walk.size();
    for (int x = to ? v : info.nodes[v].next; x >= 0; x = info.nodes.at(x).next) {
        if (result.walk.size() - prefix >= info.nodes.size()) throw std::logic_error("cyclic corridor suffix");
        result.walk.push_back(x);
    }
    return result;
}

void select(Graph& graph, Selection& selection) {
    selection.analysis.reset();
    selection.witness.reset();
    if (selection.mode == Mode::all || selection.mode == Mode::changes) return;
    selection.original_nodes = static_cast<int>(graph.nodes.size());
    selection.original_edges = static_cast<int>(graph.edges.size());
    selection.distance = -1;
    selection.min_hops = selection.max_hops = -1;
    selection.shortest_paths.clear();
    selection.longest_paths.clear();
    if (selection.mode == Mode::longest) {
        longest(graph, selection);
        return;
    }

    const bool route = selection.mode == Mode::route || selection.mode == Mode::corridor;
    const int start = node_index(graph, selection.start);
    const int target = route ? node_index(graph, selection.target) : -1;
    if (route && selection.weighted) {
        weighted_routes(graph, start, target, selection);
        return;
    }
    if (!route && selection.hops < 0)
        throw std::runtime_error("focus hops must be nonnegative");

    Rows next(graph.nodes.size());
    const Walk walk = route ? Walk::out : selection.walk;
    for (auto [u, v] : graph.edges) {
        if (walk != Walk::in) next[u].push_back(v);
        if (walk != Walk::out) next[v].push_back(u);
    }
    const auto search = breadth_first(next, {start}, route ? selection.original_nodes : selection.hops);
    std::vector<bool> keep;
    if (route) {
        keep = routes(next, search, start, target, selection);
        if (selection.mode == Mode::corridor && (selection.detour != 0 || selection.explain_corridor)) {
            corridor(graph, target, search, selection);
            return;
        }
    } else {
        keep.resize(graph.nodes.size());
        for (int v : search.order) keep[v] = true;
    }

    project(graph, keep, [&](int u, int v, std::size_t) {
        return !route || search.depth[v] == search.depth[u] + 1;
    });
}

void change_context(Graph& base, Selection& before, Graph& current, Selection& after, int hops) {
    if (hops < 0 || hops > 10000)
        throw std::runtime_error("change context hops must be between 0 and 10000");
    const auto describe = [hops](const Graph& graph, Selection& selection) {
        selection = Selection{};
        selection.mode = Mode::changes;
        selection.hops = hops;
        selection.original_nodes = static_cast<int>(graph.nodes.size());
        selection.original_edges = static_cast<int>(graph.edges.size());
    };
    describe(base, before);
    describe(current, after);

    // A shared ID has one position in the union, even when its local index
    // differs. Keep the first common ID as a possible fallback anchor.
    const auto n = base.nodes.size(), m = current.nodes.size();
    std::vector<int> old_index(n), new_index(m);
    std::vector<std::string_view> ids;
    int common = -1;
    for (std::size_t i = 0, j = 0; i < n || j < m; ) {
        const bool left = j == m || (i < n && base.nodes[i].id <= current.nodes[j].id);
        const bool right = i == n || (j < m && current.nodes[j].id <= base.nodes[i].id);
        const int index = static_cast<int>(ids.size());
        ids.push_back(left ? base.nodes[i].id : current.nodes[j].id);
        if (left && right && common < 0) common = index;
        if (left) old_index[i++] = index;
        if (right) new_index[j++] = index;
    }

    std::vector<bool> seed(ids.size());
    {
        const auto diff = compare(base, current);
        if (diff.nodes.empty() && diff.edges.empty()) return;
        const auto mark = [&](std::string_view id) {
            seed[std::lower_bound(ids.begin(), ids.end(), id) - ids.begin()] = true;
        };
        for (const auto& node : diff.nodes) mark(node.from);
        for (const auto& edge : diff.edges) {
            mark(edge.from);
            mark(edge.to);
        }
    }

    Rows next(ids.size());
    const auto connect = [&](const Graph& graph, const std::vector<int>& index) {
        for (auto [u, v] : graph.edges) {
            next[index[u]].push_back(index[v]);
            next[index[v]].push_back(index[u]);
        }
    };
    if (hops > 0) {
        connect(base, old_index);
        connect(current, new_index);
    }
    std::vector<int> starts;
    for (std::size_t i = 0; i < seed.size(); ++i)
        if (seed[i]) starts.push_back(static_cast<int>(i));
    const auto search = breadth_first(next, std::move(starts), hops);

    // A disconnected insertion or deletion can leave one side empty.
    // Add an unchanged anchor after BFS so it never expands the neighborhood.
    const auto reached = [&](int v) { return search.depth[v] >= 0; };
    int anchor = -1;
    if (std::none_of(old_index.begin(), old_index.end(), reached) ||
        std::none_of(new_index.begin(), new_index.end(), reached)) {
        if (common < 0) throw std::runtime_error("change context requires nonempty graphs");
        anchor = common;
        before.anchor = after.anchor = ids[anchor];
    }
    const auto restrict_graph = [&](Graph& graph, Selection& selection, const std::vector<int>& index) {
        std::vector<bool> keep(index.size());
        for (std::size_t i = 0; i < index.size(); ++i) {
            if (seed[index[i]]) selection.seeds.push_back(graph.nodes[i].id);
            keep[i] = reached(index[i]) || index[i] == anchor;
        }
        project(graph, keep, [](int, int, std::size_t) { return true; });
    };
    restrict_graph(base, before, old_index);
    restrict_graph(current, after, new_index);
}

}  // namespace rankline
