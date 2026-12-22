#pragma once

#include <algorithm>
#include <ostream>
#include <streambuf>
#include <string>

namespace rankline {

// Indent an existing streaming JSON writer without holding either complete
// report in memory. Delay each newline to absorb the writer's trailing LF.
class Section : public std::streambuf {
    std::ostream& out;
    const std::string padding;
    bool pending = false;

    std::streamsize xsputn(const char* s, std::streamsize size) override {
        const auto* end = s + size;
        while (s != end) {
            if (pending) out << '\n' << padding;
            const auto* stop = std::find(s, end, '\n');
            out.write(s, stop - s);
            pending = stop != end;
            s = pending ? stop + 1 : stop;
        }
        return out ? size : 0;
    }

    int_type overflow(int_type value) override {
        if (traits_type::eq_int_type(value, traits_type::eof())) return traits_type::not_eof(value);
        const auto c = traits_type::to_char_type(value);
        return xsputn(&c, 1) == 1 ? value : traits_type::eof();
    }

public:
    Section(std::ostream& destination, int spaces) : out(destination), padding(spaces, ' ') {}
};

template<typename Writer>
void section(std::ostream& out, int spaces, Writer write) {
    Section buffer(out, spaces);
    std::ostream nested(&buffer);
    write(nested);
    if (!nested) out.setstate(std::ios::badbit);
}

}  // namespace rankline
