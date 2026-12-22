CXX ?= c++
CXXFLAGS ?= -O2
# Keep project requirements even with command-line CPPFLAGS or CXXFLAGS.
RANKLINE_CXX = $(CXX) $(CPPFLAGS) $(CXXFLAGS) -Isrc -std=c++17 -Wall -Wextra -Wpedantic
PYTHON ?= python3
INSTALL ?= install
PREFIX ?= /usr/local
BINDIR ?= $(PREFIX)/bin

SOURCES := src/main.cpp src/disjoint.cpp src/route.cpp src/highlight.cpp src/stability.cpp src/pack.cpp src/pair.cpp src/compare.cpp src/help.cpp src/output.cpp src/graph.cpp src/dot.cpp src/json.cpp src/csv.cpp src/select.cpp src/reduce.cpp src/overview.cpp src/checks.cpp src/bound.cpp src/crossing.cpp src/ranking.cpp src/compact.cpp src/cycle_span.cpp src/layout.cpp src/text.cpp src/geometry.cpp src/gaps.cpp src/bridges.cpp src/intersections.cpp src/wrap_fit.cpp src/render.cpp
OBJECTS := $(patsubst src/%.cpp,build/%.o,$(SOURCES))
LAYOUT_OBJECTS := build/layout.o build/compact.o build/ranking.o build/cycle_span.o

.PHONY: all install distcheck test test-layout test-cycle-span test-auto-input test-dot-groups test-legibility test-wrap-probe test-rule-groups test-peers test-compact test-sift test-starts test-select test-corridor test-weighted-corridor test-corridor-analysis test-witness test-checks test-peaks test-reduction test-crossings test-crossing-page test-intersections test-gaps test-bound test-precedence test-fixed-order test-order-bound test-panels test-pack test-pack-wrap test-flow test-aspect test-stability test-highlight test-weighted test-route test-disjoint audit spacing-audit bridge-audit format-audit dot-reference group-reference demo check-demo bench sift-bench starts-bench pairs-bench bridges-bench compact-bench wrap-bench order-bench bound-bench route-bench corridor-bench weighted-corridor-bench witness-bench pack-bench pack-wrap-bench flow-bench cycle-span-bench reduction-bench memory package clean
all: rankline

rankline: $(OBJECTS)
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $^ $(LDLIBS) -o $@

build/%.o: src/%.cpp | build
	$(RANKLINE_CXX) -MMD -MP -c $< -o $@

build:
	mkdir -p $@

build/layout-test: tests/layout_test.cpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-layout: build/layout-test
	./build/layout-test

build/cycle-span-test: tests/cycle_span_test.cpp $(LAYOUT_OBJECTS) src/cycle_span.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

build/cycle-bound-test: tests/cycle_bound_test.cpp $(LAYOUT_OBJECTS) build/crossing.o build/bound.o src/bound.hpp src/crossing.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) build/crossing.o build/bound.o $(LDLIBS) -o $@

test-cycle-span: build/cycle-span-test build/cycle-bound-test
	./build/cycle-span-test
	./build/cycle-bound-test

build/legibility-test: tests/legibility_test.cpp $(LAYOUT_OBJECTS) build/geometry.o build/text.o src/legibility.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) build/geometry.o build/text.o $(LDLIBS) -o $@

test-legibility: build/legibility-test
	./build/legibility-test

build/wrap-probe-test: tests/wrap_probe_test.cpp $(LAYOUT_OBJECTS) build/geometry.o build/text.o src/geometry.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) build/geometry.o build/text.o $(LDLIBS) -o $@

test-wrap-probe: build/wrap-probe-test
	./build/wrap-probe-test

RULE_OBJECTS := build/graph.o build/csv.o build/json.o build/dot.o

build/auto-input-test: tests/auto_input_test.cpp $(RULE_OBJECTS) src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(RULE_OBJECTS) $(LDLIBS) -o $@

build/dot-groups-test: tests/dot_groups_test.cpp $(RULE_OBJECTS) src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(RULE_OBJECTS) $(LDLIBS) -o $@

test-dot-groups: build/dot-groups-test
	./build/dot-groups-test

test-auto-input: build/auto-input-test
	./build/auto-input-test

build/rule-groups-test: tests/rule_groups_test.cpp $(RULE_OBJECTS) src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(RULE_OBJECTS) $(LDLIBS) -o $@

test-rule-groups: build/rule-groups-test
	./build/rule-groups-test

build/peers-test: tests/peers_test.cpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-peers: build/peers-test
	./build/peers-test

build/compact-test: tests/compact_test.cpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-compact: build/compact-test
	./build/compact-test

build/starts-test: tests/starts_test.cpp tests/sift_oracle.hpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-starts: build/starts-test
	./build/starts-test

build/sift-test: tests/sift_test.cpp tests/sift_oracle.hpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-sift: build/sift-test
	./build/sift-test

build/select-test: tests/select_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-select: build/select-test
	./build/select-test

build/corridor-test: tests/corridor_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-corridor: build/corridor-test
	./build/corridor-test

build/weighted-corridor-test: tests/weighted_corridor_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-weighted-corridor: build/weighted-corridor-test
	./build/weighted-corridor-test

build/corridor-analysis-test: tests/corridor_analysis_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-corridor-analysis: build/corridor-analysis-test
	./build/corridor-analysis-test

build/witness-test: tests/witness_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-witness: build/witness-test
	./build/witness-test

build/pack-test: tests/pack_test.cpp build/pack.o src/pack.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/pack.o $(LDLIBS) -o $@

PACK_WRAP_OBJECTS := build/wrap_fit.o build/pack.o build/geometry.o build/text.o $(LAYOUT_OBJECTS)

build/pack-wrap-test: tests/pack_wrap_test.cpp $(PACK_WRAP_OBJECTS) src/wrap_fit.hpp src/pack.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(PACK_WRAP_OBJECTS) $(LDLIBS) -o $@

test-pack-wrap: build/pack-wrap-test
	./build/pack-wrap-test

build/flow-test: tests/flow_test.cpp build/pack.o src/pack.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/pack.o $(LDLIBS) -o $@

test-flow: build/flow-test
	./build/flow-test

test-pack: build/pack-test
	./build/pack-test

build/checks-test: tests/checks_test.cpp build/checks.o $(LAYOUT_OBJECTS) src/checks.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/checks.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-checks: build/checks-test
	./build/checks-test

build/peaks-test: tests/peaks_test.cpp build/checks.o build/crossing.o $(LAYOUT_OBJECTS) src/checks.hpp src/crossing.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/checks.o build/crossing.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-peaks: build/peaks-test
	./build/peaks-test

build/reduction-test: tests/reduction_test.cpp build/reduce.o $(LAYOUT_OBJECTS) src/reduce.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/reduce.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-reduction: build/reduction-test
	./build/reduction-test

build/gaps-test: tests/gaps_test.cpp build/gaps.o src/gaps.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/gaps.o $(LDLIBS) -o $@

test-gaps: build/gaps-test
	./build/gaps-test

build/intersections-test: tests/intersections_test.cpp build/intersections.o build/geometry.o build/text.o src/intersections.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/intersections.o build/geometry.o build/text.o $(LDLIBS) -o $@

test-intersections: build/intersections-test
	./build/intersections-test

build/crossing-page-test: tests/crossing_page_test.cpp build/crossing.o $(LAYOUT_OBJECTS) src/crossing.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/crossing.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-crossing-page: build/crossing-page-test
	./build/crossing-page-test

build/crossing-test: tests/crossing_test.cpp build/crossing.o $(LAYOUT_OBJECTS) src/crossing.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/crossing.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-crossings: build/crossing-test
	./build/crossing-test

build/bound-test: tests/bound_test.cpp build/bound.o $(LAYOUT_OBJECTS) src/bound.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/bound.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-bound: build/bound-test
	./build/bound-test

build/precedence-test: tests/precedence_test.cpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-precedence: build/precedence-test
	./build/precedence-test

build/fixed-order-test: tests/fixed_order_test.cpp $(LAYOUT_OBJECTS) src/layout.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-fixed-order: build/fixed-order-test
	./build/fixed-order-test

build/order-bound-test: tests/order_bound_test.cpp $(LAYOUT_OBJECTS) build/bound.o src/layout.hpp src/bound.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LAYOUT_OBJECTS) build/bound.o $(LDLIBS) -o $@

test-order-bound: build/order-bound-test
	./build/order-bound-test

build/aspect-test: tests/aspect_test.cpp src/aspect.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LDLIBS) -o $@

test-aspect: build/aspect-test
	./build/aspect-test

build/panels-test: tests/panels_test.cpp src/panels.hpp src/geometry.hpp src/layout.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< $(LDLIBS) -o $@

test-panels: build/panels-test
	./build/panels-test

build/disjoint-test: tests/disjoint_test.cpp build/disjoint.o src/disjoint.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/disjoint.o $(LDLIBS) -o $@

test-disjoint: build/disjoint-test
	./build/disjoint-test

build/route-test: tests/route_test.cpp build/route.o src/route.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/route.o $(LDLIBS) -o $@

test-route: build/route-test
	./build/route-test

build/weighted-test: tests/weighted_test.cpp build/select.o build/compare.o $(LAYOUT_OBJECTS) src/select.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/select.o build/compare.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-weighted: build/weighted-test
	./build/weighted-test

build/highlight-test: tests/highlight_test.cpp build/highlight.o build/overview.o $(LAYOUT_OBJECTS) src/highlight.hpp src/overview.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/highlight.o build/overview.o $(LAYOUT_OBJECTS) $(LDLIBS) -o $@

test-highlight: build/highlight-test
	./build/highlight-test

build/stability-test: tests/stability_test.cpp build/stability.o src/stability.hpp src/layout.hpp src/graph.hpp | build
	$(RANKLINE_CXX) $(LDFLAGS) $< build/stability.o $(LDLIBS) -o $@

test-stability: build/stability-test
	./build/stability-test

test: rankline test-layout test-cycle-span test-auto-input test-dot-groups test-legibility test-wrap-probe test-rule-groups test-peers test-compact test-sift test-starts test-select test-corridor test-weighted-corridor test-corridor-analysis test-witness test-checks test-peaks test-reduction test-crossings test-crossing-page test-intersections test-gaps test-bound test-precedence test-fixed-order test-order-bound test-panels test-pack test-pack-wrap test-flow test-aspect test-stability test-highlight test-weighted test-route test-disjoint
	$(PYTHON) tests/cli.py ./rankline
	$(PYTHON) tests/sift.py ./rankline
	$(PYTHON) tests/sift_starts.py ./rankline
	$(PYTHON) tests/compact.py ./rankline
	$(PYTHON) tests/peers.py ./rankline
	$(PYTHON) tests/rule_groups.py ./rankline
	$(PYTHON) tests/spacing.py ./rankline
	$(PYTHON) tests/wrap_auto.py ./rankline
	$(PYTHON) tests/legibility.py ./rankline
	$(PYTHON) tests/stroke_clearance.py ./rankline
	$(PYTHON) tests/first_run.py ./rankline
	$(PYTHON) tests/terminal.py ./rankline
	$(PYTHON) tests/auto_input.py ./rankline
	$(PYTHON) tests/oracle.py ./rankline
	$(PYTHON) tests/render.py ./rankline
	$(PYTHON) tests/directions.py ./rankline
	$(PYTHON) tests/edge_labels.py ./rankline
	$(PYTHON) tests/dot.py ./rankline
	$(PYTHON) tests/dot_groups.py ./rankline
	$(PYTHON) tests/selection.py ./rankline
	$(PYTHON) tests/corridor.py ./rankline
	$(PYTHON) tests/weighted_corridor.py ./rankline
	$(PYTHON) tests/corridor_analysis.py ./rankline
	$(PYTHON) tests/corridor_walk.py ./rankline
	$(PYTHON) tests/witness.py ./rankline
	$(PYTHON) tests/pack.py ./rankline
	$(PYTHON) tests/pack_wrap.py ./rankline
	$(PYTHON) tests/flow.py ./rankline
	$(PYTHON) tests/cycle_span.py ./rankline
	$(PYTHON) tests/interchange.py ./rankline
	$(PYTHON) tests/checks.py ./rankline
	$(PYTHON) tests/crossing_limits.py ./rankline
	$(PYTHON) tests/output.py ./rankline
	$(PYTHON) tests/themes.py ./rankline
	$(PYTHON) tests/reduction.py ./rankline
	$(PYTHON) tests/overview.py ./rankline
	$(PYTHON) tests/disconnected.py ./rankline
	$(PYTHON) tests/crossing_details.py ./rankline
	$(PYTHON) tests/crossing_page.py ./rankline
	$(PYTHON) tests/crossing_points.py ./rankline
	$(PYTHON) tests/crossing_marks.py ./rankline
	$(PYTHON) tests/bridges.py ./rankline
	$(PYTHON) tests/budget.py ./rankline
	$(PYTHON) tests/ports.py ./rankline
	$(PYTHON) tests/csv_graph.py ./rankline
	$(PYTHON) tests/help_topics.py ./rankline
	$(PYTHON) tests/longest.py ./rankline
	$(PYTHON) tests/fit.py ./rankline
	$(PYTHON) tests/sections.py ./rankline
	$(PYTHON) tests/rank_roundtrip.py ./rankline
	$(PYTHON) tests/geometry_report.py ./rankline
	$(PYTHON) tests/caption_clearance.py ./rankline
	$(PYTHON) tests/wrapping.py ./rankline
	$(PYTHON) tests/lower_bound.py ./rankline
	$(PYTHON) tests/precedence.py ./rankline
	$(PYTHON) tests/order_file.py ./rankline
	$(PYTHON) tests/reuse_order.py ./rankline
	$(PYTHON) tests/order_bound.py ./rankline
	$(PYTHON) tests/comparison.py ./rankline
	$(PYTHON) tests/compare_io.py ./rankline
	$(PYTHON) tests/revision_svg.py ./rankline
	$(PYTHON) tests/baseline_view.py ./rankline
	$(PYTHON) tests/pair_cli.py ./rankline
	$(PYTHON) tests/pair_svg.py ./rankline
	$(PYTHON) tests/alignment.py ./rankline
	$(PYTHON) tests/context.py ./rankline
	$(PYTHON) tests/neighborhood.py ./rankline
	$(PYTHON) tests/joint_fit.py ./rankline
	$(PYTHON) tests/movement_checks.py ./rankline
	$(PYTHON) tests/highlight.py ./rankline
	$(PYTHON) tests/highlight_cli.py ./rankline
	$(PYTHON) tests/weighted.py ./rankline
	$(PYTHON) tests/weighted_cli.py ./rankline
	$(PYTHON) tests/route_facts.py ./rankline
	$(PYTHON) tests/route_cli.py ./rankline
	$(PYTHON) tests/disjoint.py ./rankline
	$(PYTHON) tests/node_disjoint.py ./rankline
	$(PYTHON) tests/route_limits.py ./rankline

format-audit: rankline
	$(PYTHON) -B scripts/format_audit.py ./rankline

bridge-audit: rankline
	$(PYTHON) -B tests/bridge_pixels.py ./rankline

spacing-audit: rankline
	$(PYTHON) tests/geometry_audit.py ./rankline --spacing compact
	$(PYTHON) tests/caption_clearance.py ./rankline --stress --spacing compact
	$(PYTHON) tests/geometry_audit.py ./rankline --spacing roomy
	$(PYTHON) tests/caption_clearance.py ./rankline --stress --spacing roomy

audit: rankline
	$(PYTHON) tests/geometry_audit.py ./rankline
	$(PYTHON) tests/caption_clearance.py ./rankline --stress

group-reference: rankline
	$(PYTHON) -B tests/group_reference.py ./rankline

dot-reference: rankline
	$(PYTHON) tests/dot_reference.py ./rankline

demo: rankline | build
	./rankline examples/tram.rank --stats --report build/tram-wide.json -o build/tram-wide.svg
	./rankline examples/tram.rank --compact-cycles --stats --report build/tram.json -o build/tram.svg
	./rankline examples/tram.rank --compact-cycles --output-format order -o build/tram.order
	./rankline examples/tram.rank --compact-cycles --reuse-order build/tram.order -o build/tram-replayed.svg
	cmp build/tram.svg build/tram-replayed.svg
	./rankline --input-format auto examples/episode.dot --output-format rank -o build/episode.rank
	./rankline --input-format dot examples/episode.dot --stats --report build/episode.json --bridges 12 -o build/episode.svg
	./rankline build/episode.rank --bridges 12 --report build/episode-flat.json -o build/episode-flat.svg
	cmp build/episode.svg build/episode-flat.svg
	cmp build/episode.json build/episode-flat.json
	./rankline examples/broadcast.rank --pack auto --fit 1920x1080 --wrap auto --stats --report build/broadcast-grid.json -o build/broadcast-grid.svg
	./rankline examples/broadcast.rank --pack flow --fit 1920x1080 --wrap auto --stats --report build/broadcast.json -o build/broadcast.svg
	./rankline examples/broadcast.rank --pack flow --fit 1920x1080 --wrap auto --check --min-label-px 16 --stats --report build/broadcast-check.json
	./rankline examples/survey.rank --pack auto --direction lr --fit 1600x1200 --report build/survey-default.json -o build/survey-default.svg
	./rankline examples/survey.rank --pack auto --direction lr --fit 1600x1200 --wrap auto --stats --report build/survey.json -o build/survey.svg
	./rankline examples/survey.rank --pack auto --direction lr --fit 1600x1200 --wrap auto --check --min-label-px 17 --stats --report build/survey-check.json
	./rankline examples/festival.rank --pack auto --fit 1280x720 --stats --report build/festival.json -o build/festival.svg
	./rankline examples/festival.rank --fit 1280x720 --stats --report build/festival-wide.json -o build/festival-wide.svg
	./rankline examples/festival.rank --pack auto --fit 720x1280 --theme dark --stats --report build/festival-tall.json -o build/festival-tall.svg
	./rankline examples/festival.rank --pack auto --fit 1280x720 --check --min-label-px 12 --max-crossings 0 --require-optimal --report build/festival-check.json --stats
	./rankline examples/release.rank --stats --report build/release.json -o build/release.svg
	./rankline examples/braid.rank --stats --passes 0 -o build/braid-before.svg
	./rankline examples/braid.rank --stats -o build/braid-after.svg
	./rankline examples/order.rank --direction lr --stats -o build/order.svg
	./rankline examples/decisions.rank --stats --geometry --report build/geometry.json -o build/decisions.svg
	./rankline --input-format dot examples/retry.dot --stats -o build/retry.svg
	./rankline --input-format dot examples/retry.dot --theme dark -o build/retry-dark.svg
	./rankline --input-format dot examples/retry.dot --theme mono -o build/retry-mono.svg
	./rankline examples/transit.rank --route west gate --output-format rank -o build/corridor-route.rank
	./rankline examples/transit.rank --corridor west gate --detour 0 --output-format rank -o build/corridor-zero.rank
	cmp build/corridor-route.rank build/corridor-zero.rank
	./rankline examples/transit.rank --corridor west gate --detour 1 --stats --report build/corridor.json -o build/corridor.svg
	./rankline examples/transit.rank --corridor west gate --highlight --stats --report build/corridor-full.json -o build/corridor-full.svg
	./rankline examples/transit.rank --corridor west gate --detour 2 --collapse-cycles --stats --report build/corridor-groups.json -o build/corridor-groups.svg
	./rankline examples/transit.rank --route west gate --direction lr --stats --report build/route.json -o build/route.svg
	./rankline examples/transit.rank --route west gate --highlight --direction lr --stats --report build/highlight.json -o build/highlight.svg
	./rankline examples/exhibition.rank --longest --highlight --collapse-cycles --theme dark --direction lr --stats --report build/chain-highlight.json -o build/chain-highlight.svg
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 --via-edge station park --output-format walk -o build/return-walk.json
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 --output-format corridor -o build/airport-table.json
	./rankline examples/transit.rank --corridor west gate --via-node depot --output-format walk -o build/no-walk.json
	python3 -B scripts/corridor_walk.py build/airport-table.json --edge station park >build/offline-walk.json
	cmp build/return-walk.json build/offline-walk.json
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 --highlight --explain-corridor --stats --report build/allowance.json -o build/allowance.svg
	./rankline examples/transit.rank --corridor west gate --detour 1 --explain-corridor --stats --output-format report -o build/change-link.json
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 --highlight --stats --report build/eight.json -o build/eight.svg
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 14 --stats --report build/fourteen.json -o build/fourteen.svg
	./rankline examples/connections.rank --corridor center terminal --weighted --detour 0 --output-format json -o build/zero-cost.json
	./rankline examples/connections.rank --route center terminal --weighted --output-format json -o build/route-cost.json
	cmp build/zero-cost.json build/route-cost.json
	./rankline examples/connections.rank --route center terminal --weighted --highlight --stats --report build/weighted.json -o build/weighted.svg
	./rankline examples/harbor.rank --route start gallery --weighted --explain-route --highlight --stats --report build/harbor.json -o build/harbor.svg
	./rankline examples/interchange.rank --route start end --explain-route --stats --report build/interchange.json -o build/interchange.svg
	./rankline examples/express.rank --route start end --weighted --explain-route --stats --report build/express.json -o build/express.svg
	./rankline examples/deliveries.rank --explain-crossings --stats -o build/deliveries-before.svg
	./rankline examples/deliveries.rank --sift 12 --explain-crossings --stats --report build/deliveries.json -o build/deliveries.svg
	./rankline examples/book.rank --stats -o build/book-before.svg
	./rankline examples/book.rank --compact-ranks --stats --report build/book.json -o build/book.svg
	./rankline examples/gala.rank --stats -o build/gala-before.svg
	./rankline examples/gala.rank --same-layer proofs rehearsal --same-layer rehearsal crew --before proofs rehearsal --before rehearsal crew --stats --report build/gala.json -o build/gala.svg
	./rankline examples/gala.rank --order-file examples/gala.order --output-format order -o build/gala.order
	./rankline examples/matinee.rank --reuse-order examples/gala.order --stats --report build/matinee.json -o build/matinee.svg
	./rankline examples/release.rank --spacing compact --fit 920x620 --stats --report build/compact.json -o build/compact.svg
	./rankline examples/release.rank --spacing roomy --fit 920x620 --stats --report build/roomy.json -o build/roomy.svg
	./rankline examples/concert.rank --direction auto --fit 600x1024 --stats -o build/concert-page.svg
	./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto --stats --report build/concert-fit.json -o build/concert-fit.svg
	./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --direction auto --fit 1024x768 --wrap auto --stats --report build/lanes-fit.json -o build/lanes-fit.svg
	./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 --stats -o build/patchbay-first.svg
	./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 --sift-starts 8 --stats --report build/patchbay-starts.json -o build/patchbay-starts.svg
	./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto --check --min-label-px 15 --stats --report build/concert-readable.json
	./rankline examples/transit.rank --focus market --stats -o build/focus.svg
	./rankline --input-format json examples/backup.json -o build/backup.svg
	./rankline examples/order.rank --fit 960x540 --direction auto --theme dark --report build/slide.json -o build/slide.svg
	./rankline examples/dispatch.rank --direction lr --exact-budget 474 --explain-crossings --stats --report build/dispatch.json -o build/dispatch.svg
	./rankline examples/transfer.rank --output-format rank -o build/transfer.rank
	./rankline examples/transfer.rank --stats -o build/transfer.svg
	./rankline examples/braid.rank --before a b --before x y --explain-crossings --stats --report build/pinned.json -o build/pinned.svg
	./rankline examples/braid.rank --order-file examples/channels.order --output-format order -o build/channels.order
	./rankline examples/second-show.rank --reuse-order build/channels.order --explain-crossings --stats --report build/second-show.json -o build/second-show.svg
	./rankline examples/relay.rank --before n m --exact-budget 498 --explain-crossings --stats --report build/relay.json -o build/relay.svg
	./rankline examples/docks.rank --order-file examples/docks.order --exact-budget 0 --lower-bound --explain-crossings --stats --report build/docks.json -o build/docks.svg
	./rankline examples/release-next.rank --compare examples/release.rank --stats --report build/release-changes.json -o build/release-changes.svg
	./rankline examples/release-next.rank --compare examples/release.rank --output-format changes -o build/changes.json
	./rankline examples/release-next.rank --compare examples/release.rank --compare-view before --stats --report build/baseline.json -o build/baseline.svg
	./rankline examples/release-next.rank --compare examples/release.rank --compare-view both --stats --report build/pair.json -o build/pair.svg
	./rankline examples/lanes-next.rank --output-format csv -o build/lanes-next.csv
	./rankline --input-format auto --compare examples/lanes.rank --compare-view both --stats --report build/mixed.json -o build/mixed.svg <build/lanes-next.csv 2>build/mixed.log
	grep -F 'input csv, baseline rank' build/mixed.log
	./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --stats --report build/lanes.json -o build/lanes.svg
	./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --align-order --stats --report build/aligned.json -o build/aligned.svg
	./rankline examples/restoration-next.rank --compare examples/restoration.rank --change-context 1 --compare-view both --stats --report build/context-review.json -o build/context-review.svg
	./rankline examples/release-next.rank --compare examples/release.rank --compare-view both --direction auto --fit 1600x400 --stats --report build/wide-pair.json -o build/wide-pair.svg
	@status=0; ./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --check --max-reversed-pairs 0 --max-layer-moves 7 --report build/movement-check.json 2>build/movement-check.log || status=$$?; test "$$status" = 3
	./rankline examples/channels.rank --passes 0 --lower-bound --explain-crossings --stats --report build/channels.json -o build/channels.svg
	./rankline examples/cells.rank --passes 0 --lower-bound --explain-crossings --stats --report build/bound.json -o build/bound.svg
	./rankline examples/repair.rank --stats -o build/repair.svg
	./rankline examples/concert.rank --wrap 19 --direction lr --stats --geometry --report build/concert.json -o build/concert.svg
	./rankline examples/exhibition.rank --longest --collapse-cycles --stats --report build/longest.json -o build/longest.svg
	./rankline --input-format csv examples/handoff.csv --stats -o build/handoff.svg
	./rankline --input-format csv examples/handoff.csv --output-format csv -o build/handoff-export.csv
	./rankline --input-format csv examples/transfers.csv --output-format json -o build/transfers.json
	./rankline examples/ports.rank --port-gap 18 --direction lr --stats -o build/ports.svg
	./rankline examples/patchbay.rank --direction lr --exact-budget 345600 --stats --report build/patchbay.json -o build/patchbay.svg
	./rankline examples/biclique.rank --explain-crossings --stats --report build/crossings.json -o build/crossings.svg
	@status=0; ./rankline examples/freight.rank --passes 0 --check --max-crossings 2 --max-edge-crossings 1 --max-boundary-crossings 1 --stats --report build/freight.json 2>build/freight.log || status=$$?; test "$$status" = 3
	grep -F 'Edge 0 (zero-based) "air" -> "west"' build/freight.log
	./rankline examples/freight.rank --passes 0 --mark-crossings 2 --stats -o build/freight.svg
	./rankline examples/freight.rank --check --max-crossings 0 --max-edge-crossings 0 --max-boundary-crossings 0 --stats --report build/freight-clear.json
	./rankline examples/freight.rank -o build/freight-clear.svg
	./rankline examples/biclique.rank --crossing-pairs 2 --stats --report build/studio-page.json -o build/studio-page.svg
	./rankline examples/biclique.rank --output-format report --crossing-pairs 2 --crossing-offset 2 -o build/studio-tail.json
	./rankline examples/studio-live.rank --direction auto --fit 960x620 --geometry --crossing-pairs 3 --stats --report build/studio-live.json -o build/studio-live.svg
	./rankline examples/studio-live.rank --compare examples/biclique.rank --compare-view both --direction auto --fit 1280x720 --geometry --crossing-pairs 3 --stats --report build/studio-both.json -o build/studio-both.svg
	./rankline examples/studio-live.rank --direction auto --fit 960x620 --geometry --mark-crossings 3 --stats --report build/marked.json -o build/marked.svg
	./rankline examples/studio-live.rank --direction auto --fit 960x620 --mark-crossings 1 --crossing-offset 1 --theme dark --stats -o build/marked-single.svg
	./rankline examples/studio-live.rank --compare examples/biclique.rank --compare-view both --direction auto --fit 1280x720 --geometry --mark-crossings 3 --stats --report build/marked-pair.json -o build/marked-pair.svg
	./rankline examples/studio-live.rank --direction auto --fit 960x620 --geometry --bridges 3 --stats --report build/bridges.json -o build/bridges.svg
	./rankline examples/studio-live.rank --compare examples/biclique.rank --compare-view both --direction auto --fit 1280x720 --geometry --bridges 3 --stats --report build/bridges-both.json -o build/bridges-both.svg
	./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 --sift-starts 8 --bridges 11 --stats -o build/bridges-mix.svg
	./rankline examples/desks.rank --direction lr --passes 0 --stats -o build/desks-before.svg
	./rankline examples/desks.rank --direction lr --stats -o build/desks-after.svg
	./rankline examples/services.rank --collapse-cycles --stats --report build/overview.json -o build/overview.svg
	./rankline examples/dependencies.rank --stats -o build/dependencies.svg
	./rankline examples/dependencies.rank --reduce-transitive --stats --report build/reduced.json -o build/reduced.svg
	./rankline examples/dependencies.rank --reduce-transitive --keep-labeled --stats -o build/trace.svg
	./rankline --input-format json examples/backup.json --output-format dot -o build/backup.dot
	./rankline examples/build.rank --check --acyclic --max-crossings 0 --report build/build-check.json

check-demo: demo
	cmp docs/tram.svg build/tram.svg
	cmp docs/tram.json build/tram.json
	cmp docs/tram-wide.svg build/tram-wide.svg
	cmp docs/tram-wide.json build/tram-wide.json
	cmp examples/tram.order build/tram.order
	cmp docs/episode.svg build/episode.svg
	cmp docs/episode.json build/episode.json
	cmp examples/episode.rank build/episode.rank
	cmp docs/broadcast.svg build/broadcast.svg
	cmp docs/broadcast.json build/broadcast.json
	cmp docs/broadcast-grid.svg build/broadcast-grid.svg
	cmp docs/broadcast-grid.json build/broadcast-grid.json
	cmp docs/broadcast-check.json build/broadcast-check.json
	cmp docs/survey.svg build/survey.svg
	cmp docs/survey.json build/survey.json
	cmp docs/survey-default.svg build/survey-default.svg
	cmp docs/survey-default.json build/survey-default.json
	cmp docs/survey-check.json build/survey-check.json
	cmp docs/festival.svg build/festival.svg
	cmp docs/festival.json build/festival.json
	cmp docs/festival-wide.svg build/festival-wide.svg
	cmp docs/festival-wide.json build/festival-wide.json
	cmp docs/festival-tall.svg build/festival-tall.svg
	cmp docs/festival-tall.json build/festival-tall.json
	cmp docs/festival-check.json build/festival-check.json
	cmp docs/release.svg build/release.svg
	cmp docs/release.json build/release.json
	cmp docs/braid-before.svg build/braid-before.svg
	cmp docs/braid-after.svg build/braid-after.svg
	cmp docs/order.svg build/order.svg
	cmp docs/decisions.svg build/decisions.svg
	cmp docs/geometry.json build/geometry.json
	cmp docs/retry.svg build/retry.svg
	cmp docs/retry-dark.svg build/retry-dark.svg
	cmp docs/retry-mono.svg build/retry-mono.svg
	cmp docs/corridor.json build/corridor.json
	cmp docs/corridor.svg build/corridor.svg
	cmp docs/corridor-full.json build/corridor-full.json
	cmp docs/corridor-full.svg build/corridor-full.svg
	cmp docs/corridor-groups.json build/corridor-groups.json
	cmp docs/corridor-groups.svg build/corridor-groups.svg
	cmp docs/route.svg build/route.svg
	cmp docs/highlight.svg build/highlight.svg
	cmp docs/highlight.json build/highlight.json
	cmp docs/chain-highlight.svg build/chain-highlight.svg
	cmp docs/chain-highlight.json build/chain-highlight.json
	cmp docs/airport-table.json build/airport-table.json
	cmp docs/return-walk.json build/return-walk.json
	cmp docs/no-walk.json build/no-walk.json
	cmp docs/eight.svg build/allowance.svg
	cmp docs/allowance.json build/allowance.json
	cmp docs/change-link.json build/change-link.json
	$(PYTHON) -B scripts/corridor_walk.py build/allowance.json --node depot
	$(PYTHON) -B scripts/corridor_walk.py build/allowance.json --edge station park
	$(PYTHON) -B scripts/corridor_walk.py - --node depot <build/change-link.json
	cmp docs/eight.svg build/eight.svg
	cmp docs/eight.json build/eight.json
	cmp docs/fourteen.svg build/fourteen.svg
	cmp docs/fourteen.json build/fourteen.json
	cmp docs/weighted.svg build/weighted.svg
	cmp docs/weighted.json build/weighted.json
	cmp docs/harbor.svg build/harbor.svg
	cmp docs/harbor.json build/harbor.json
	cmp docs/interchange.svg build/interchange.svg
	cmp docs/interchange.json build/interchange.json
	cmp docs/express.svg build/express.svg
	cmp docs/express.json build/express.json
	cmp docs/deliveries-before.svg build/deliveries-before.svg
	cmp docs/deliveries.svg build/deliveries.svg
	cmp docs/deliveries.json build/deliveries.json
	cmp docs/book-before.svg build/book-before.svg
	cmp docs/book.svg build/book.svg
	cmp docs/book.json build/book.json
	cmp docs/gala-before.svg build/gala-before.svg
	cmp docs/gala.svg build/gala.svg
	cmp docs/gala.json build/gala.json
	cmp docs/matinee.svg build/matinee.svg
	cmp docs/matinee.json build/matinee.json
	cmp docs/compact.json build/compact.json
	cmp docs/compact.svg build/compact.svg
	cmp docs/roomy.json build/roomy.json
	cmp docs/roomy.svg build/roomy.svg
	cmp docs/concert-page.svg build/concert-page.svg
	cmp docs/concert-fit.svg build/concert-fit.svg
	cmp docs/concert-fit.json build/concert-fit.json
	cmp docs/concert-readable.json build/concert-readable.json
	@status=0; ./rankline examples/concert.rank --direction auto --fit 600x1024 --check --min-label-px 15 --stats --report build/concert-small.json 2>build/label-size.log || status=$$?; test "$$status" = 3
	grep -Fq 'Smallest label font is 10 px, minimum 15 px. This layout needs at least 900x804 px.' build/label-size.log
	cmp docs/concert-small.json build/concert-small.json
	cmp docs/lanes-fit.svg build/lanes-fit.svg
	cmp docs/lanes-fit.json build/lanes-fit.json
	./rankline examples/gala.rank --order-file examples/gala.order --output-format report -o build/gala-file.json
	cmp docs/gala.json build/gala-file.json
	./rankline examples/gala.rank --order-file build/gala.order --output-format order -o build/gala-again.order
	cmp build/gala.order build/gala-again.order
	@status=0; ./rankline examples/gala.rank --same-layer drafts proofs --check 2>build/gala-conflict.log || status=$$?; test "$$status" = 1
	grep -Fq '"drafts" -> "captions"' build/gala-conflict.log
	./rankline examples/book.rank --compact-ranks --check --max-crossings 0 --require-optimal
	./rankline examples/deliveries.rank --sift 12 --check --max-crossings 5
	./rankline examples/deliveries.rank --exact-budget 777600 --check --max-crossings 5 --require-optimal
	./rankline examples/express.rank --route start end --weighted --check --min-node-disjoint 3 --min-disjoint 3 --max-route-cost 18
	@status=0; ./rankline examples/interchange.rank --route start end --check --min-node-disjoint 2 --min-disjoint 2 2>build/hub-check.log || status=$$?; test "$$status" = 3
	./rankline examples/interchange.rank --route start end --check --max-route-cost 4 --min-disjoint 2
	@status=0; ./rankline examples/harbor.rank --route start gallery --weighted --check --max-route-cost 32 --min-disjoint 2 2>build/harbor-check.log || status=$$?; test "$$status" = 3
	cmp docs/focus.svg build/focus.svg
	cmp docs/backup.svg build/backup.svg
	cmp docs/dependencies.svg build/dependencies.svg
	cmp docs/reduced.svg build/reduced.svg
	cmp docs/reduced.json build/reduced.json
	cmp docs/trace.svg build/trace.svg
	cmp docs/slide.svg build/slide.svg
	cmp docs/slide.json build/slide.json
	cmp docs/dispatch.svg build/dispatch.svg
	cmp docs/dispatch.json build/dispatch.json
	./rankline examples/dispatch.rank --check --require-optimal --max-crossings 1 --exact-budget 474
	cmp docs/transfer.svg build/transfer.svg
	./rankline build/transfer.rank -o build/transfer-copy.svg
	cmp build/transfer.svg build/transfer-copy.svg
	./rankline build/transfer.rank --output-format rank -o build/transfer-copy.rank
	cmp build/transfer.rank build/transfer-copy.rank
	cmp docs/pinned.svg build/pinned.svg
	cmp docs/pinned.json build/pinned.json
	cmp docs/second-show.svg build/second-show.svg
	cmp docs/second-show.json build/second-show.json
	cmp docs/relay.svg build/relay.svg
	cmp docs/relay.json build/relay.json
	./rankline examples/relay.rank --before n m --check --require-optimal --max-crossings 4 --exact-budget 498
	@status=0; ./rankline examples/relay.rank --before n m --check --require-optimal --exact-budget 497 2>build/relay-check.log || status=$$?; test "$$status" = 3
	./rankline examples/second-show.rank --reuse-order build/channels.order --check --require-optimal --max-crossings 1
	./rankline examples/braid.rank --order-file build/channels.order --check --require-optimal --max-crossings 1
	./rankline examples/braid.rank --order-file build/channels.order --output-format order | cmp - build/channels.order
	cmp docs/channels.svg build/channels.svg
	cmp docs/channels.json build/channels.json
	./rankline examples/channels.rank --check --lower-bound --passes 0 --require-optimal --max-crossings 1
	cmp docs/release-changes.svg build/release-changes.svg
	cmp docs/release-changes.json build/release-changes.json
	cmp docs/changes.json build/changes.json
	cmp docs/baseline.json build/baseline.json
	cmp docs/baseline.svg build/baseline.svg
	cmp docs/pair.svg build/pair.svg
	cmp docs/pair.json build/pair.json
	cmp docs/lanes.svg build/mixed.svg
	cmp docs/lanes.json build/mixed.json
	cmp docs/lanes.svg build/lanes.svg
	cmp docs/lanes.json build/lanes.json
	cmp docs/aligned.svg build/aligned.svg
	cmp docs/aligned.json build/aligned.json
	cmp docs/context-review.svg build/context-review.svg
	cmp docs/context-review.json build/context-review.json
	cmp docs/wide-pair.svg build/wide-pair.svg
	cmp docs/wide-pair.json build/wide-pair.json
	cmp docs/movement-check.json build/movement-check.json
	./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --check --max-reversed-pairs 0 --max-layer-moves 7 --align-order
	./rankline examples/lanes-next.rank --compare examples/lanes.rank --compare-view both --align-order --check --max-crossings 3 --require-optimal
	./rankline examples/release-next.rank --compare examples/release.rank --compare-view before --output-format changes | cmp - docs/changes.json
	./rankline examples/release-next.rank --compare examples/release.rank --compare-view after | cmp - docs/release-changes.svg
	@status=0; ./rankline examples/release-next.rank --compare examples/release.rank --check --unchanged 2>build/revision-check.log || status=$$?; test "$$status" = 3
	cmp docs/docks.svg build/docks.svg
	cmp docs/docks.json build/docks.json
	./rankline examples/docks.rank --order-file examples/docks.order --exact-budget 0 --lower-bound --check --require-optimal --max-crossings 5
	cmp docs/bound.svg build/bound.svg
	cmp docs/bound.json build/bound.json
	./rankline examples/cells.rank --check --lower-bound --passes 0 --require-optimal --max-crossings 7
	cmp docs/repair.svg build/repair.svg
	cmp docs/concert.svg build/concert.svg
	cmp docs/concert.json build/concert.json
	cmp docs/longest.svg build/longest.svg
	cmp docs/longest.json build/longest.json
	cmp docs/handoff.svg build/handoff.svg
	./rankline --input-format csv build/handoff-export.csv -o build/handoff-copy.svg
	cmp build/handoff.svg build/handoff-copy.svg
	./rankline --input-format json build/transfers.json --output-format csv -o build/transfers-export.csv
	./rankline --input-format csv build/transfers-export.csv --output-format json -o build/transfers-copy.json
	cmp build/transfers.json build/transfers-copy.json
	cmp docs/ports.svg build/ports.svg
	cmp docs/patchbay-first.svg build/patchbay-first.svg
	cmp docs/patchbay-starts.svg build/patchbay-starts.svg
	cmp docs/patchbay-starts.json build/patchbay-starts.json
	./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 --sift-starts 3 -o build/patchbay-third.svg
	cmp docs/patchbay-starts.svg build/patchbay-third.svg
	cmp docs/patchbay.svg build/patchbay.svg
	cmp docs/patchbay.json build/patchbay.json
	./rankline examples/patchbay.rank --check --require-optimal --max-crossings 11 --exact-budget 345600
	./rankline examples/patchbay.rank --before a b --check --require-optimal --max-crossings 11 --exact-budget 172800
	cmp docs/freight.json build/freight.json
	cmp docs/freight.svg build/freight.svg
	cmp docs/freight-clear.json build/freight-clear.json
	cmp docs/freight-clear.svg build/freight-clear.svg
	cmp docs/crossings.svg build/studio-page.svg
	cmp docs/studio-page.json build/studio-page.json
	cmp docs/studio-tail.json build/studio-tail.json
	cmp docs/studio-live.svg build/studio-live.svg
	cmp docs/studio-live.json build/studio-live.json
	cmp docs/studio-both.svg build/studio-both.svg
	cmp docs/studio-both.json build/studio-both.json
	cmp docs/marked.svg build/marked.svg
	cmp docs/marked-single.svg build/marked-single.svg
	cmp docs/marked-pair.svg build/marked-pair.svg
	cmp docs/bridges.svg build/bridges.svg
	cmp docs/bridges-both.svg build/bridges-both.svg
	cmp docs/bridges-mix.svg build/bridges-mix.svg
	cmp docs/studio-live.json build/bridges.json
	cmp docs/studio-both.json build/bridges-both.json
	cmp docs/studio-live.json build/marked.json
	cmp docs/studio-both.json build/marked-pair.json
	$(PYTHON) -B scripts/crossing_pixels.py build/studio-live.json >build/positions.txt
	grep -Fq '(518.70, 306.75) px' build/positions.txt
	$(PYTHON) -B scripts/crossing_pixels.py - <build/studio-both.json >build/paired-positions.txt
	grep -Fq '(278.80, 488.54) px' build/paired-positions.txt
	grep -Fq '(875.86, 493.99) px' build/paired-positions.txt
	cmp docs/crossings.svg build/crossings.svg
	cmp docs/crossings.json build/crossings.json
	cmp docs/desks-before.svg build/desks-before.svg
	cmp docs/desks-after.svg build/desks-after.svg
	cmp docs/overview.svg build/overview.svg
	cmp docs/overview.json build/overview.json
	./rankline --input-format dot build/backup.dot -o build/backup-from-dot.svg
	cmp build/backup.svg build/backup-from-dot.svg
	@status=0; ./rankline examples/release.rank --check --acyclic --max-crossings 0 --report build/cycle-check.json 2>build/cycle-check.log || status=$$?; test "$$status" = 3
	cmp docs/cycle-check.json build/cycle-check.json

bench: rankline
	$(PYTHON) scripts/benchmark.py ./rankline

wrap-bench: rankline
	$(PYTHON) -B scripts/wrap_bench.py ./rankline

compact-bench: rankline
	$(PYTHON) -B scripts/compact_bench.py ./rankline

bridges-bench: rankline
	$(PYTHON) -B scripts/bridges_bench.py ./rankline

pairs-bench: rankline
	$(PYTHON) -B scripts/pairs_bench.py ./rankline

starts-bench: rankline
	$(PYTHON) -B scripts/starts_bench.py ./rankline

sift-bench: rankline
	$(PYTHON) -B scripts/sift_bench.py ./rankline

order-bench: rankline
	$(PYTHON) scripts/order_bench.py ./rankline

bound-bench: rankline
	$(PYTHON) scripts/order_bound_bench.py ./rankline

pack-wrap-bench: rankline
	$(PYTHON) -B scripts/pack_wrap_bench.py ./rankline

cycle-span-bench: rankline
	$(PYTHON) -B scripts/cycle_span_bench.py ./rankline

flow-bench: rankline
	$(PYTHON) -B scripts/flow_bench.py ./rankline

pack-bench: rankline
	$(PYTHON) -B scripts/pack_bench.py ./rankline

witness-bench: rankline
	$(PYTHON) -B scripts/witness_bench.py ./rankline

weighted-corridor-bench: rankline
	$(PYTHON) -B scripts/weighted_corridor_bench.py ./rankline

corridor-bench: rankline
	$(PYTHON) -B scripts/corridor_bench.py ./rankline

route-bench: rankline
	$(PYTHON) scripts/route_bench.py ./rankline

reduction-bench: rankline
	$(PYTHON) scripts/reduction_bench.py ./rankline

memory: rankline
	$(PYTHON) scripts/memory.py ./rankline

install: rankline
	$(INSTALL) -d "$(DESTDIR)$(BINDIR)"
	$(INSTALL) -m 755 rankline "$(DESTDIR)$(BINDIR)/rankline"

distcheck: package
	$(PYTHON) -B scripts/distcheck.py --make "$(MAKE)"

package: | build
	$(PYTHON) scripts/package.py

clean:
	$(RM) build/tram.order build/tram-replayed.svg build/tram.svg build/tram.json build/tram-wide.svg build/tram-wide.json
	$(RM) build/cycle-span-test build/cycle-bound-test
	$(RM) build/dot-groups-test build/episode.rank build/episode.svg build/episode.json build/episode-flat.json build/episode-flat.svg
	$(RM) build/flow-test build/broadcast.svg build/broadcast.json build/broadcast-grid.svg build/broadcast-grid.json build/broadcast-check.json
	$(RM) build/pack-wrap-test build/survey.svg build/survey.json build/survey-default.svg build/survey-default.json build/survey-check.json
	$(RM) build/festival.svg build/festival.json build/festival-wide.svg build/festival-wide.json build/festival-tall.svg build/festival-tall.json build/festival-check.json
	$(RM) rankline build/*.o build/*.d build/layout-test build/select-test build/checks-test build/release.svg build/release.json build/order.svg build/decisions.svg build/retry.svg build/braid-before.svg build/braid-after.svg
	$(RM) build/corridor-route.rank build/corridor-zero.rank build/corridor.json build/corridor.svg build/corridor-full.json build/corridor-full.svg build/corridor-groups.json build/corridor-groups.svg
	$(RM) build/rankline-*-source.tar.gz build/route.json build/route.svg build/focus.svg
	$(RM) build/build-check.json build/cycle-check.json build/cycle-check.log
	$(RM) build/slide.svg build/slide.json
	$(RM) build/relay.svg build/relay.json build/relay-check.log
	$(RM) build/second-show.json build/second-show.svg
	$(RM) build/legibility-test
	$(RM) build/wrap-probe-test
	$(RM) build/starts-test build/sift-test build/compact-test build/peers-test build/rule-groups-test
	$(RM) build/disjoint-test build/route-test build/weighted-test build/highlight-test build/stability-test build/aspect-test build/panels-test build/order-bound-test build/fixed-order-test build/precedence-test build/pinned.svg build/pinned.json build/channels.order
	$(RM) build/pair.json build/pair.svg
	$(RM) build/lanes-next.csv build/mixed.log build/mixed.json build/mixed.svg
	$(RM) build/lanes.json build/lanes.svg build/aligned.json build/aligned.svg
	$(RM) build/context-review.svg build/context-review.json
	$(RM) build/wide-pair.svg build/wide-pair.json
	$(RM) build/movement-check.json build/movement-check.log
	$(RM) build/baseline.json build/baseline.svg
	$(RM) build/release-changes.svg build/release-changes.json build/changes.json build/revision-check.log
	$(RM) build/docks.svg build/docks.json
	$(RM) build/channels.svg build/channels.json
	$(RM) build/bound-test build/bound.svg build/bound.json
	$(RM) build/concert.svg build/concert.json build/repair.svg build/geometry.json build/dispatch.svg build/dispatch.json
	$(RM) build/transfer.svg build/transfer-copy.svg build/transfer.rank build/transfer-copy.rank
	$(RM) build/longest.svg build/longest.json
	$(RM) build/highlight.svg build/highlight.json build/chain-highlight.svg build/chain-highlight.json
	$(RM) build/airport-table.json build/return-walk.json build/no-walk.json build/offline-walk.json
	$(RM) build/allowance.json build/allowance.svg build/change-link.json
	$(RM) build/zero-cost.json build/route-cost.json build/eight.svg build/eight.json build/fourteen.svg build/fourteen.json
	$(RM) build/weighted.svg build/weighted.json
	$(RM) build/harbor.svg build/harbor.json build/harbor-check.log
	$(RM) build/interchange.svg build/interchange.json build/hub-check.log
	$(RM) build/express.svg build/express.json
	$(RM) build/concert-small.json build/concert-readable.json build/label-size.log
	$(RM) build/concert-page.svg build/concert-fit.svg build/concert-fit.json build/lanes-fit.svg build/lanes-fit.json
	$(RM) build/compact.svg build/compact.json build/roomy.svg build/roomy.json
	$(RM) build/gala.order build/gala-again.order build/gala-file.json build/matinee.svg build/matinee.json
	$(RM) build/gala-before.svg build/gala.svg build/gala.json build/gala-conflict.log
	$(RM) build/book-before.svg build/book.svg build/book.json
	$(RM) build/deliveries-before.svg build/deliveries.svg build/deliveries.json
	$(RM) build/handoff.svg build/handoff-export.csv build/handoff-copy.svg
	$(RM) build/transfers.json build/transfers-export.csv build/transfers-copy.json
	$(RM) build/patchbay-first.svg build/patchbay-starts.svg build/patchbay-starts.json build/patchbay-third.svg
	$(RM) build/ports.svg build/patchbay.svg build/patchbay.json
	$(RM) build/bridges.svg build/bridges-both.svg build/bridges-mix.svg build/bridges.json build/bridges-both.json
	$(RM) build/marked.svg build/marked-single.svg build/marked-pair.svg build/marked.json build/marked-pair.json
	$(RM) build/studio-live.svg build/studio-live.json build/studio-both.svg build/studio-both.json
	$(RM) build/positions.txt build/paired-positions.txt
	$(RM) build/freight.json build/freight.log build/freight.svg build/freight-clear.json build/freight-clear.svg
	$(RM) build/studio-page.svg build/studio-page.json build/studio-tail.json
	$(RM) build/crossings.svg build/crossings.json
	$(RM) build/pack-test build/witness-test build/corridor-analysis-test build/weighted-corridor-test build/corridor-test build/peaks-test build/auto-input-test build/gaps-test build/intersections-test build/crossing-page-test build/crossing-test build/desks-before.svg build/desks-after.svg
	$(RM) build/overview.svg build/overview.json
	$(RM) build/reduction-test build/dependencies.svg build/reduced.svg build/reduced.json build/trace.svg
	$(RM) build/retry-dark.svg build/retry-mono.svg
	$(RM) build/backup.svg build/backup.dot build/backup-from-dot.svg

-include $(OBJECTS:.o=.d)
