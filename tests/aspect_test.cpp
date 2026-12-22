#include "aspect.hpp"

#include <algorithm>
#include <iostream>
#include <limits>
#include <stdexcept>

int main() {
    // Compute an independent answer where the direct products are small.
    // Scaling each rectangle independently to the integer limit leaves its
    // aspect unchanged and exercises the overflow-sensitive comparisons.
    const int limit = std::numeric_limits<int>::max();
    int checked = 0;
    for (int a = 1; a <= 16; ++a)
    for (int b = 1; b <= 16; ++b)
    for (int c = 1; c <= 16; ++c)
    for (int d = 1; d <= 16; ++d) {
        const bool better = std::max(3*a, 4*b) * std::min(3*c, 4*d)
                         <= std::max(3*c, 4*d) * std::min(3*a, 4*b);
        const int m = limit / std::max(a, b), n = limit / std::max(c, d);
        if (rankline::prefer_four_three(a, b, c, d) != better ||
            rankline::prefer_four_three(a*m, b*m, c*n, d*n) != better)
            throw std::logic_error("inconsistent aspect comparison");
        checked += 2;
    }
    std::cout << "Aspect comparison passed on " << checked << " small and scaled pairs\n";
}
