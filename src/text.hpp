#pragma once

#include <string>
#include <string_view>
#include <vector>

namespace rankline {

// Wrap previously validated UTF-8 into display lines. Return the longest
// estimated column count, including an overwide unbreakable sequence.
// Optionally lower *next_width to the first larger width where any
// rejected unit might fit. Identical lines are guaranteed below it.
int wrap(std::string_view label, int columns, std::vector<std::string>& lines,
         int* next_width = nullptr);

}  // namespace rankline
