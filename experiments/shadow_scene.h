#ifndef LEONARDO_SHADOW_SCENE_H
#define LEONARDO_SHADOW_SCENE_H
#include "shadow_area.h"

inline Rect rect(double x, double y, double dx, double dy) {
    return {x-dx, y-dy, x+dx, y+dy};
}

// Both tracks are development fixtures. One sweeps a pair of interlocking bars.
// The second track adds occluders, vertical motion, aperture resizing and a reversal.
inline Shot setup(int track, double t, Rect& view) {
    double a = 6.283185307179586 * t;
    view = rect(0.31 * std::sin(a), 0.11 * std::cos(a), 3.2, 1.8);
    Shot s{rect(2.4*t-1.2, 0.6*std::cos(a), 0.86, 0.55), 4.0,
           {{rect(-0.9+1.8*t, 0.07, 0.18, 0.82), 0.83},
            {rect(0.1, 0.55*std::sin(a), 0.96, 0.13), 1.18}}};
    if (track == 1) {
        s.light = rect(0.89*std::sin(2*a), 0.5-0.91*t, 0.73+0.21*std::cos(a), 0.41);
        s.blocks[0].z = 0.67 + 0.32*std::cos(a);
        s.blocks.push_back({rect(0.3*std::cos(a), -0.51, 0.58, 0.22), 1.52});
        s.blocks.push_back({rect(1.1-1.6*t, 0.6, 0.16, 0.39), 0.21});
    }
    return s;
}
#endif
