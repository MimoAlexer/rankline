#pragma once

#include <utility>
#include <vector>

namespace rankline {

// Frequencies of target positions on a single rank. At most 50,000
// interlayer segments cross any boundary, so individual buckets fit in int.
class Frequencies {
    std::vector<int> tree;

public:
    void reset(int width) { tree.assign(width + 1, 0); }

    int below(int end) const {
        int total = 0;
        for (int i = end; i > 0; i -= i & -i) total += tree[i];
        return total;
    }

    // The zero-based item in sorted order. Return its position and the
    // zero-based index among equal positions. The caller supplies a rank
    // strictly below the total count. Binary lifting skips entire subtrees.
    std::pair<int, int> locate(int item) const {
        const int width = static_cast<int>(tree.size()) - 1;
        int step = 1, position = 0;
        while (step <= width / 2) step *= 2;
        for (; step; step /= 2) {
            const int end = position + step;
            if (end <= width && tree[end] <= item) {
                position = end;
                item -= tree[end];
            }
        }
        return {position, item};
    }

    void add(int position) {
        for (int i = position + 1; i < static_cast<int>(tree.size()); i += i & -i) ++tree[i];
    }
};

}  // namespace rankline
