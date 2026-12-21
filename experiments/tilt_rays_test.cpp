#include "tilt_rays.h"
#include <cassert>
#include <limits>

using tilt::Quad;
using tilt::Scene;
using tilt::rays::Sampler;
using tilt::rays::midpoint;

namespace {
Scene centred() {
    return {{0,0,0}, {0,0,1}, {{0,0,2}, {1,0,0}, {0,1,0}}, {}};
}

void near(double value, double expected) {
    assert(std::abs(value - expected) < 1e-13);
}

void rejected(const Scene& s, int side = 1) {
    try {
        midpoint(s, side);
        assert(false);
    } catch (const std::invalid_argument&) {}
}
} // namespace

int main() {
    Scene s = centred();
    const Sampler open(s);
    near(open(.5,.5), 1);
    near(open(0,1), 4.0/9);
    near(midpoint(s, 2), 64.0/81);

    const Quad middle{{0,0,1}, {.25,0,0}, {0,.25,0}};
    const Quad far{{2,0,1}, {.25,0,0}, {0,.25,0}};
    s.blocks = {far};
    near(midpoint(s, 4), midpoint(centred(), 4));
    s.blocks = {middle};
    const Sampler saved(s);
    s.blocks.clear();
    assert(saved(.5,.5) == 0 && saved(.75,.75) == 0);
    near(saved.clear(.5,.5), 1);
    near(saved(.9,.5), open(.9,.5));

    // Overlap, duplicate and a fourth blocker with its own visible shadow.
    s.blocks = {far, middle, middle, {{.25,0,1}, {0,.25,0}, {.25,0,0}}};
    const Sampler overlap(s);
    for (double a : {.375, .625, .875}) assert(overlap(a,.5) == 0);
    near(overlap(.125,.5), open(.125,.5));
    s.blocks.push_back(far);
    rejected(s);

    // A skew tilted blocker. The two rays hit opposite sides of its sloping edge.
    s.blocks = {{{0,0,1}, {.25,0,.125}, {.25,.25,0}}};
    const Sampler skew(s);
    assert(skew(.875,.6875) == 0);
    near(skew(.125,.6875), open(.125,.6875));
    // At y = 0 the tilted +u edge projects to x = 4/9, short of 15/32.
    near(skew(.734375,.5), open(.734375,.5));
    std::swap(s.blocks[0].u, s.blocks[0].v);
    assert(Sampler(s)(.875,.6875) == 0);

    // A vertical plane with parallel, backwards and forward rays.
    s.blocks = {{{.25,0,1}, {0,.25,0}, {0,0,.25}}};
    near(Sampler(s)(.5,.5), 1);
    near(Sampler(s)(.25,.5), open(.25,.5));
    assert(Sampler(s)(.75,.5) == 0);

    s = centred();
    s.normal = {1,0,0};
    const Sampler horizon(s);
    assert(horizon.clear(.25,.5) == 0 && horizon(.5,.5) == 0);
    near(horizon(1,.5), 8.0/25);
    near(midpoint(s, 2), 8.0/81);
    s.normal = tilt::unit({1,0,1e-12});
    near(Sampler(s)(.5,.5), 1e-12);

    s.point = {3,4,-1};
    s.normal = {0,0,1};
    s.light = {{4,4,1}, {1,0,.5}, {.5,1,0}};
    near(Sampler(s)(.5,.5), 12.0/25);
    const double off_centre = Sampler(s)(.25,.75);
    std::swap(s.light.u, s.light.v);
    near(Sampler(s)(.75,.25), off_centre);
    s.blocks = {middle};
    s.blocks[0].c = {3.5,4,0};
    assert(Sampler(s)(.5,.5) == 0);
    s.blocks[0].c.z = .5; // touches lowest source vertex depth
    rejected(s);

    rejected(centred(), 0);
    s = centred();
    s.blocks = {middle};
    s.blocks[0].u.z = 1;
    rejected(s);
    s.blocks[0] = {{0,0,1}, {0,.25,0}, {0,0,.25}};
    rejected(s);
    s.blocks[0] = middle;
    s.blocks[0].v = middle.u;
    rejected(s);
    s.blocks[0].u = s.blocks[0].v = {.1,.3,.2};
    rejected(s);
    s.blocks[0] = {{0,0,1}, {1e-9,0,0}, {0,1e-9,0}};
    assert(midpoint(s, 1) == 0);
    near(Sampler(s)(.51,.5), open(.51,.5));
    s = centred();
    s.normal = {0,0,2};
    rejected(s);
    s = centred();
    s.light.u = {0,0,1};
    rejected(s);
    s.light.u = {0,0,0};
    rejected(s);
    s = centred();
    s.light.c.x = 100;
    rejected(s);
    s.light.c.x = std::numeric_limits<double>::quiet_NaN();
    rejected(s);
}
