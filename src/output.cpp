#include "output.hpp"

#include <cerrno>
#include <cstdio>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <streambuf>
#include <sys/stat.h>
#include <system_error>
#include <unistd.h>
#include <vector>

namespace rankline {
namespace {
namespace fs = std::filesystem;
using std::string;

[[noreturn]] void collision() {
    throw std::runtime_error("order file and output destinations must be distinct from one another and from the graph inputs");
}

// Check the diagnostic stream first. Otherwise an error such as a failed
// --acyclic assertion could itself be appended to the input or an output.
// Do not attempt to print a collision error into the protected file.
void protect_diagnostics(const string& input, const string& output, const string& report) {
    struct stat err{};
    if (::fstat(STDERR_FILENO, &err) < 0 || !S_ISREG(err.st_mode)) return;
    const auto alias = [&](const string& path, int fallback) {
        if (path.empty()) return false;
        struct stat st{};
        const int status = path == "-" ? ::fstat(fallback, &st) : ::stat(path.c_str(), &st);
        return status == 0 && st.st_dev == err.st_dev && st.st_ino == err.st_ino;
    };
    if (alias(input, STDIN_FILENO) || alias(output, STDOUT_FILENO) || alias(report, -1)) {
        std::cerr.setstate(std::ios::badbit);
        collision();
    }
}

// Resolve parent directories for names that do not yet exist. For existing
// files compare device and inode, including redirects onto regular files.
class Paths {
    std::vector<fs::path> named;
    std::vector<std::pair<dev_t, ino_t>> identities;

    void remember(const struct stat& st) {
        if (!S_ISREG(st.st_mode)) return;
        const auto key = std::make_pair(st.st_dev, st.st_ino);
        for (const auto& identity : identities) {
            if (identity == key) collision();
        }
        identities.push_back(key);
    }

public:
    void add(const string& path, bool input) {
        if (path.empty()) return;
        struct stat st{};
        if (path == "-") {
            if (::fstat(input ? STDIN_FILENO : STDOUT_FILENO, &st) == 0) remember(st);
            return;
        }
        fs::path p(path);
        const auto status = input ? fs::status(p) : fs::symlink_status(p);
        if (!input && (p.filename().empty() || (fs::exists(status) && !fs::is_regular_file(status)))) {
            throw std::runtime_error("expected a regular file (no symlinks): " + path);
        }
        if (input || fs::exists(status)) {
            if (::stat(p.c_str(), &st) < 0) throw std::system_error(errno, std::generic_category(), path);
            remember(st);
        }
        if (!input) {
            const auto parent = p.has_parent_path() ? p.parent_path() : fs::path(".");
            const auto resolved = fs::canonical(parent) / p.filename();
            for (const auto& name : named) {
                if (name == resolved) collision();
            }
            named.push_back(resolved);
        }
    }
};

// Keep staging on the descriptor created by mkstemp. Buffering is bounded
// independently of output size and no second open of the path is needed.
class FileBuffer final : public std::streambuf {
    int fd;
    const string& name;
    char block[65536];

    int sync() override {
        const char* next = pbase();
        while (next < pptr()) {
            const auto n = ::write(fd, next, static_cast<std::size_t>(pptr() - next));
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) throw std::system_error(n == 0 ? EIO : errno, std::generic_category(), name);
            next += n;
        }
        setp(block, block + sizeof(block));
        return 0;
    }

    int_type overflow(int_type c) override {
        sync();
        if (!traits_type::eq_int_type(c, traits_type::eof())) {
            *pptr() = traits_type::to_char_type(c);
            pbump(1);
        }
        return traits_type::not_eof(c);
    }

public:
    FileBuffer(int descriptor, const string& label) : fd(descriptor), name(label) {
        setp(block, block + sizeof(block));
    }
};

class Staged {
    fs::path destination;
    string temp;

public:
    Staged() = default;
    Staged(const Staged&) = delete;
    Staged& operator=(const Staged&) = delete;

    ~Staged() {
        if (!temp.empty()) ::unlink(temp.c_str());
    }

    void prepare(const string& name, const Writer& write) {
        destination = name;
        string pattern = (destination.parent_path() / ".rankline-XXXXXX").string();
        const int fd = ::mkstemp(pattern.data());
        if (fd < 0) throw std::system_error(errno, std::generic_category(), name);
        temp.swap(pattern);
        try {
            FileBuffer buffer(fd, name);
            std::ostream stream(&buffer);
            stream.exceptions(std::ios::badbit | std::ios::failbit);
            write(stream);
            stream.flush();
        } catch (...) {
            ::close(fd);
            throw;
        }
        if (::close(fd) < 0) throw std::system_error(errno, std::generic_category(), name);
    }

    void commit() {
        if (temp.empty()) return;
        fs::rename(temp, destination);
        temp.clear();
    }
};

}  // namespace

bool message_collision(int argc, char* const argv[], Message kind) noexcept {
    struct stat err{}, out{}, other{};
    const auto regular = [](int fd, struct stat& st) {
        return ::fstat(fd, &st) == 0 && S_ISREG(st.st_mode);
    };
    const bool errors = regular(STDERR_FILENO, err);
    const bool output = regular(STDOUT_FILENO, out);
    const auto same = [](const struct stat& a, const struct stat& b) {
        return a.st_dev == b.st_dev && a.st_ino == b.st_ino;
    };
    if (kind == Message::usage && errors && output && same(err, out)) return true;
    const bool info = kind == Message::information && output;
    if (!errors && !info) return false;
    const auto protected_file = [&] {
        return (errors && same(err, other)) || (info && same(out, other));
    };
    if (regular(STDIN_FILENO, other) && protected_file()) return true;

    // Parsing may have failed before even reaching a filename. Look at
    // every token only on this exceptional path. No path is opened.
    for (int i = 1; i < argc; ++i)
        if (::stat(argv[i], &other) == 0 && protected_file()) return true;
    return false;
}

void check_paths(const std::string& input, const std::string& output, const std::string& report,
                 const std::string& order, const std::string& baseline) {
    if (!baseline.empty()) protect_diagnostics(baseline, output, report);
    if (!order.empty()) protect_diagnostics(order, output, report);
    protect_diagnostics(input, output, report);
    // A graph may legitimately be compared against itself. Check each
    // read-only snapshot against the order file and both destinations.
    const auto check = [&](const string& graph) {
        Paths paths;
        paths.add(graph, true);
        paths.add(order, true);
        paths.add(output, false);
        paths.add(report, false);
    };
    check(input);
    if (!baseline.empty()) check(baseline);
}

void write_outputs(const string& output, const string& report,
                   const Writer& primary, const Writer& diagnostics) {
    Staged main_file, side_file;
    if (!report.empty()) side_file.prepare(report, diagnostics);
    if (output == "-") {
        primary(std::cout);
        if (!std::cout.flush()) throw std::runtime_error("cannot write standard output");
    } else if (!output.empty()) {
        main_file.prepare(output, primary);
    }
    // Prepare both files before replacing either. The individual POSIX renames
    // are atomic, but the pair is not one transaction.
    main_file.commit();
    side_file.commit();
}

}  // namespace rankline
