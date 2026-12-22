#pragma once

#include "render.hpp"

namespace rankline {

// Rendering is the only stage with access to paint. Colors are never
// substituted on a serialized SVG, where they could occur inside labels.
struct Paint {
    const char* fill;
    const char* stroke;
    const char* text;
};

struct Palette {
    const char *canvas, *rule, *guide, *edge, *arc, *focus, *crossing;
    Paint node, source, sink, caption, feedback, panel;
    Paint added, edited, removed;
    Paint highlighted, muted, required;
};

inline const Palette& palette(Theme theme) {
    static constexpr Palette light{
        "#f8faf9", "#ccd9d7", "#5c7876", "#506d7b", "#b75328", "#69459e", "#b21f60",
        {"#ffffff", "#758d98", "#193242"}, {"#105e61", "#18726d", "#ffffff"},
        {"#dcf3ea", "#18726d", "#193242"}, {"#f1f6f6", "#b9ced1", "#193242"},
        {"#fffaf4", "#e6b58f", "#8d391d"}, {"#fff2e5", "#e6b58f", "#8d391d"},
        {"#d6f5e0", "#006948", "#133b31"}, {"#f1eaff", "#6541a3", "#342356"}, {"#fff0ec", "#943821", "#592415"},
        {"#e6f1ff", "#1b5eaa", "#103965"}, {"#f2f6f6", "#aabcc1", "#4d656e"},
        {"#f4ebff", "#6a3698", "#412657"}
    };
    static constexpr Palette dark{
        "#101b25", "#3c5867", "#9bb8bd", "#a5c4d3", "#ffa56d", "#d6b5ff", "#ff90c0",
        {"#173040", "#68889c", "#e5f2ef"}, {"#7edcc4", "#6aceab", "#0b2d30"},
        {"#194135", "#6aceab", "#e5f2ef"}, {"#1d3442", "#527487", "#e5f2ef"},
        {"#432d24", "#cf8f65", "#ffd9b8"}, {"#362b28", "#cf8f65", "#ffd9b8"},
        {"#113d36", "#6ce0ae", "#e1fff1"}, {"#392956", "#c6a8ff", "#f9f2ff"}, {"#45271e", "#ffb09a", "#fff2ee"},
        {"#16365c", "#82c0ff", "#eff7ff"}, {"#172733", "#496173", "#abc0cd"},
        {"#352344", "#e1afff", "#f9f1ff"}
    };
    static constexpr Palette mono{
        "#ffffff", "#aaaaaa", "#595959", "#444444", "#111111", "#000000", "#000000",
        {"#ffffff", "#666666", "#111111"}, {"#222222", "#111111", "#ffffff"},
        {"#dddddd", "#444444", "#111111"}, {"#ffffff", "#888888", "#111111"},
        {"#ffffff", "#444444", "#111111"}, {"#f4f4f4", "#888888", "#111111"},
        {"#eeeeee", "#111111", "#111111"}, {"#ffffff", "#111111", "#111111"}, {"#ffffff", "#222222", "#222222"},
        {"#ffffff", "#000000", "#000000"}, {"#fafafa", "#a0a0a0", "#595959"},
        {"#f1f1f1", "#111111", "#000000"}
    };
    return theme == Theme::mono ? mono : theme == Theme::dark ? dark : light;
}

}  // namespace rankline
