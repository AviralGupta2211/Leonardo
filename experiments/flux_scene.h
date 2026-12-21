#pragma once

#include <array>
#include <cmath>
#include <initializer_list>
#include <iterator>

namespace flux_scene {

struct Sample {
    std::array<double, 3> v, axis;
    double radius, rough;
    std::array<double, 3> color;
    bool hit;
};

namespace detail {
using Vec = std::array<double, 3>;

inline Vec operator+(Vec a, Vec b) {
    return {a[0]+b[0], a[1]+b[1], a[2]+b[2]};
}
inline Vec operator-(Vec a, Vec b) {
    return {a[0]-b[0], a[1]-b[1], a[2]-b[2]};
}
inline Vec operator*(Vec a, double s) {
    return {a[0]*s, a[1]*s, a[2]*s};
}
inline double dot(Vec a, Vec b) {
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
}
inline Vec cross(Vec a, Vec b) {
    return {a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]};
}
inline Vec unit(Vec a) {
    return a * (1 / std::sqrt(dot(a, a)));
}

struct Metal {
    Vec color;
    double rough;
};

struct Sphere {
    Vec center;
    double radius;
    Metal metal;
};

struct Frame {
    double time;
    Vec eye, forward, right, up, light;
    double emitter;
    std::array<Sphere, 20> spheres;
};

// Two opposing volutes. Each strand unwinds in the image plane while a
// travelling wave lifts the smaller beads out of the plane of the two cores.
inline Frame animate(double t) {
    constexpr Metal copper{{5.2, 1.48, 0.64}, 0.30};
    constexpr Metal lagoon{{0.38, 3.35, 4.70}, 0.42};
    constexpr Metal gold{{4.80, 3.33, 1.30}, 0.13};
    struct Bead {
        double x, y, radius;
        Metal right, left;
    };
    constexpr Bead strand[] = {
        {2.40,  0.52, 1.410, copper, lagoon},
        {0.35, -1.35, 0.860, gold,   gold},
        {2.12, -1.90, 0.625, lagoon, copper},
        {3.54, -1.62, 0.495, lagoon, copper},
        {4.41, -0.66, 0.380, gold,   gold},
        {4.62,  0.41, 0.300, copper, lagoon},
        {4.39,  1.32, 0.240, copper, lagoon},
        {3.92,  1.97, 0.186, gold,   gold},
        {3.35,  2.34, 0.140, lagoon, copper},
        {2.76,  2.49, 0.104, lagoon, copper},
    };

    Frame f{};
    static_assert(2 * std::size(strand) == f.spheres.size());
    f.time = t;
    const double phase = 3.141592653589793 * t;
    const double yaw = 0.68 * (0.5 - t);
    const double pitch = -0.21 * std::sin(phase + 0.3);
    f.forward = {-std::sin(yaw)*std::cos(pitch), -std::sin(pitch),
                 -std::cos(yaw)*std::cos(pitch)};
    f.right = {std::cos(yaw), 0, -std::sin(yaw)};
    f.up = cross(f.right, f.forward);
    f.eye = f.forward * (-14.7 + 0.36*std::sin(phase));

    // Sweep against the camera so the highlights cross the faces of the
    // spheres. Keep the entire light outside every pair's common tangent cone.
    f.light = {-7.5*std::cos(phase + 0.15), 1.6 + 4.8*std::sin(phase + 0.85), 40};
    f.emitter = 10.6 - 3.1*std::cos(2*phase + 0.5);

    int index = 0;
    for (int side : {1, -1}) {
        const double beat = 1.7*phase + side*0.7;
        const double turn = 0.135 * std::sin(beat);
        const double c = std::cos(turn), s = std::sin(turn);
        int i = 0;
        for (const Bead& b : strand) {
            const double dx = b.x - strand[0].x, dy = b.y - strand[0].y;
            const double lift = (0.14 + 0.02*i) * std::sin(beat - 0.65*i - 0.40);
            const Vec p{side*(strand[0].x + c*dx - s*dy),
                        side*(strand[0].y + s*dx + c*dy), lift};
            f.spheres[index++] = {p, b.radius, side > 0 ? b.right : b.left};
            ++i;
        }
    }
    return f;
}
} // namespace detail

// Perspective film coordinates, top left (0,0), bottom right (1,1).
// Only the primary ray selects a surface. The emitter is a lighting input.
inline Sample pixel(double x, double y, double t) {
    using namespace detail;
    // Build only the requested instant, once per rendering thread.
    thread_local Frame frame = animate(t);
    if (frame.time != t) frame = animate(t);
    const Vec ray = unit(frame.forward * 14 + frame.right * ((x-0.5)*32/3)
                         + frame.up * ((0.5-y)*6));

    const Sphere* hit = nullptr;
    double nearest = 0;
    for (const auto& ball : frame.spheres) {
        const Vec offset = ball.center - frame.eye;
        const double along = dot(ray, offset);
        const Vec perp = offset - ray * along;
        const double chord2 = ball.radius*ball.radius - dot(perp, perp);
        if (chord2 <= 0) continue;
        const double distance = along - std::sqrt(chord2);
        if (distance > 0 && (!hit || distance < nearest)) {
            nearest = distance;
            hit = &ball;
        }
    }
    if (!hit) return {};

    const Vec point = frame.eye + ray * nearest;
    const Vec n = unit(point - hit->center);
    // Rotate camera right onto the tangent plane by the shortest rotation
    // from camera back to n. Visible normals never face straight forward.
    const Vec tangent = frame.right - (n - frame.forward)
                        * (dot(n, frame.right) / (1 - dot(n, frame.forward)));
    const Vec bitangent = cross(n, tangent);
    auto local = [&](Vec d) -> Vec { return {dot(tangent, d), dot(bitangent, d), dot(n, d)}; };
    const Vec v = local(ray * -1);
    if (v[2] <= 0) return {};
    const Vec to_light = frame.light - point;
    const double inv_d = 1 / std::sqrt(dot(to_light, to_light));
    return {v, local(to_light * inv_d), frame.emitter * inv_d, hit->metal.rough,
            hit->metal.color, true};
}

} // namespace flux_scene
