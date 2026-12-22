#pragma once

#include <functional>
#include <iosfwd>
#include <string>

namespace rankline {

using Writer = std::function<void(std::ostream&)>;

// Before normal path validation, a malformed command or a request for help
// can still identify files that must never receive a diagnostic or guide.
enum class Message { usage, information };
bool message_collision(int argc, char* const argv[], Message kind) noexcept;

// Empty names suppress that output. A single dash denotes stdin/stdout.
void check_paths(const std::string& input, const std::string& output, const std::string& report,
                 const std::string& order = {}, const std::string& baseline = {});
void write_outputs(const std::string& output, const std::string& report,
                   const Writer& primary, const Writer& diagnostics);

}  // namespace rankline
