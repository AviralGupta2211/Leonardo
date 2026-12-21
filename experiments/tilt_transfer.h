#ifndef LEONARDO_EXPERIMENTS_TILT_TRANSFER_H
#define LEONARDO_EXPERIMENTS_TILT_TRANSFER_H

#include "tilt.h"

namespace tilt {

inline Scene transfer(int index, int count) {
    if (index < 0 || index >= count)
        throw std::invalid_argument("Expected 0 <= index < count");

    const double t = (index + 0.5) / count;
    const double a = 6.283185307179586 * t;
    using std::cos;
    using std::sin;

    // Roll the rectangle in its own plane. All plane normals have z = 1
    // before normalization, so the reference tangent is always defined.
    const auto panel = [](V centre, V normal, double roll, double w, double h) {
        const V x = unit(cross({0, 1, 0}, normal));
        const V y = cross(unit(normal), x);
        const double c = cos(roll), s = sin(roll);
        return Quad{centre, (x*c + y*s)*w, (y*c - x*s)*h};
    };

    Scene scene;
    scene.point = {-0.85 + 0.63*sin(a), -0.35 + 0.47*cos(a), 0.08*sin(2*a)};
    scene.normal = unit({-0.54 + 0.50*sin(a), 0.52*cos(2*a + 0.4), 0.79});
    scene.light = panel(
        {1.15 + 0.36*cos(2*a), 0.35 + 0.41*sin(a + 0.3), 4.85 + 0.15*sin(a)},
        {0.41 + 0.16*sin(a), -0.29 + 0.18*cos(a), 1}, 0.48*sin(a) - 0.24, 1.28, 0.86);

    scene.blocks = {
        panel({-0.42 + 0.29*cos(a), -0.17 + 1.48*sin(a - 0.25), 1.25},
              {0.36, 0.14*cos(a), 1}, 0.31 + 0.7*sin(a), 0.23, 0.13),
        panel({0.16 + 0.32*sin(a), -0.12 - 1.72*sin(a + 0.28), 1.78},
              {0.48 + 0.15*sin(a), -0.18, 1}, 0.92 - a, 0.34, 0.16),
        panel({0.25 - 0.38*cos(a), 0.08 + 1.94*sin(a + 0.11), 2.39},
              {0.33 + 0.18*cos(a), 0.21, 1}, a + 0.45, 0.43, 0.24),
        panel({0.82 + 0.31*cos(2*a), 0.17 - 2.18*sin(a - 0.41), 3.0},
              {0.54, -0.23*sin(a), 1}, -0.53 + 0.9*cos(a), 0.56, 0.27)
    };
    return scene;
}

} // namespace tilt

#endif
