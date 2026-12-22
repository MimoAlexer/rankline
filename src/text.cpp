#include "text.hpp"

#include <algorithm>
#include <cstdint>

namespace rankline {
namespace {

using std::string;
using std::string_view;
using std::vector;

// UTF-8 validity and the decoded label length are checked during input.
unsigned scalar(string_view text, std::size_t& index) {
    unsigned c = static_cast<unsigned char>(text[index++]);
    if (c < 128) return c;
    int tail = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
    c &= 0x3f >> tail;
    while (tail-- > 0) c = (c << 6) | (text[index++] & 63);
    return c;
}

bool extender(unsigned c) {
    return (c >= 0x300 && c <= 0x36f) || (c >= 0x1ab0 && c <= 0x1aff)
        || (c >= 0x1dc0 && c <= 0x1dff) || (c >= 0x20d0 && c <= 0x20ff)
        || (c >= 0xfe00 && c <= 0xfe0f) || (c >= 0xfe20 && c <= 0xfe2f)
        || (c >= 0x1f3fb && c <= 0x1f3ff) || (c >= 0xe0020 && c <= 0xe007f)
        || (c >= 0xe0100 && c <= 0xe01ef);
}

// An estimate for the fallback monospace font. Keep component widths for
// joined sequences so a reader without a matching ligature has space.
int width(unsigned c) {
    if (c == '\t') return 4;
    if (c == 0x200d || extender(c)) return 0;
    if ((c >= 0x1100 && c <= 0x115f) || (c >= 0x2e80 && c <= 0xa4cf)
        || (c >= 0xac00 && c <= 0xd7af) || (c >= 0xf900 && c <= 0xfaff)
        || (c >= 0xff01 && c <= 0xff60) || c >= 0x1f000) return 2;
    return 1;
}

struct Unit {
    std::size_t end;
    int columns;
    bool space, break_after;
};

void read_units(string_view text, string& visible, vector<Unit>& units) {
    visible.clear();
    units.clear();
    int regional = 0;
    bool joined = false;
    for (std::size_t i = 0; i < text.size();) {
        const auto begin = i;
        const auto c = scalar(text, i);
        if (c == '\t') visible += "    ";
        else visible.append(text, begin, i - begin);
        const bool space = c == ' ' || c == '\t';
        const bool flag = c >= 0x1f1e6 && c <= 0x1f1ff;
        const bool continuation = extender(c) || c == 0x200d || joined || (flag && regional % 2);
        if (!units.empty() && continuation && !space && !units.back().space) {
            auto& previous = units.back();
            previous.end = visible.size();
            previous.columns += width(c);
        } else {
            const bool soft = space || c == '-' || c == '/' || c == 0x2010;
            units.push_back({visible.size(), width(c), space, soft});
        }
        joined = c == 0x200d;
        regional = flag ? regional + 1 : 0;
    }
}

int paragraph(const string& visible, const vector<Unit>& units, int limit, vector<string>& lines,
              int* next_width) {
    if (units.empty()) lines.emplace_back();
    int longest = 0;
    for (std::size_t first = 0; first < units.size();) {
        int used = 0, preferred_width = 0;
        std::size_t end = first, preferred = first;
        bool content = false;
        while (end < units.size()) {
            const auto& unit = units[end];
            // Always consume one unit, including an overwide joined sequence.
            if (end > first && used + unit.columns > limit) {
                // Record the rejection before rewinding to a word break.
                // Earlier accepted units also fit at every larger width.
                if (next_width) *next_width = std::min(*next_width, used + unit.columns);
                break;
            }
            ++end;
            used += unit.columns;
            content = content || !unit.space;
            if (content && unit.break_after) {
                preferred = end;
                preferred_width = used;
            }
        }
        if (end < units.size() && preferred > first) {
            used = preferred_width;
            end = preferred;
        }
        const auto offset = first ? units[first - 1].end : 0;
        lines.emplace_back(visible, offset, units[end - 1].end - offset);
        longest = std::max(longest, used);
        first = end;
    }
    return longest;
}

}  // namespace

int wrap(std::string_view label, int columns, std::vector<std::string>& lines, int* next_width) {
    // Short plain identifiers dominate the large, unlabeled graph case.
    if (label.size() <= static_cast<std::size_t>(columns)
        && std::all_of(label.begin(), label.end(), [](unsigned char c) { return c >= 32 && c < 127; })) {
        lines.emplace_back(label);
        return static_cast<int>(label.size());
    }
    string visible;
    vector<Unit> units;
    int longest = 0;
    for (;;) {
        const auto end = label.find('\n');
        read_units(label.substr(0, end), visible, units);
        longest = std::max(longest, paragraph(visible, units, columns, lines, next_width));
        if (end == string_view::npos) return longest;
        label.remove_prefix(end + 1);
    }
}

}  // namespace rankline
