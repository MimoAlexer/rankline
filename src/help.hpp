#pragma once

#include <string_view>

namespace rankline {

// Empty topic selects the index. Empty result indicates an unknown topic.
std::string_view help(std::string_view topic);

}  // namespace rankline
