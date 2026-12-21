"""Small CPU-only geometry and cap coverage checks for the flux proof scene."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include "experiments/flux_scene.h"
#include "experiments/flux_native.h"
#include <cassert>
#include <set>

using namespace flux_scene::detail;
using flux_scene::pixel;

void check_clearance() {
    // Cover the intervals too. Over half a step the bead speed is bounded by
    // hypot(2.8 * .135, .32) * 1.7*pi < 3. Light speed plus radius rate is
    // at most (hypot(7.5, 4.8) + 2*3.1) * pi < 48.
    constexpr int steps = 512;
    constexpr double dt = 0.5 / steps;
    for (int i = 0; i <= steps; ++i) {
        auto f = animate(double(i)/steps);
        for (auto& b : f.spheres) b.radius += 3*dt;
        for (const auto& a : f.spheres) {
            for (const auto& b : f.spheres) {
                if (&b <= &a) continue;
                // Outside the double cone of internal common tangents the
                // two silhouettes are disjoint. Check the full light ball.
                const Vec d = b.center - a.center;
                const double sum = a.radius + b.radius;
                const double sine = sum / std::sqrt(dot(d,d));
                assert(sine < 1);
                const Vec apex = a.center + d * (a.radius/sum);
                const Vec l = f.light - apex;
                const double axial = std::abs(dot(l, unit(d)));
                const double radial = std::sqrt(dot(l,l) - axial*axial);
                assert(radial*std::sqrt(1 - sine*sine) - axial*sine > f.emitter + 48*dt);
            }
        }
    }
}

int main() {
    check_clearance();
    const auto start = animate(0), mid = animate(0.5);
    assert(start.eye != mid.eye && start.light != mid.light && start.emitter != mid.emitter);
    assert(start.spheres[1].center != mid.spheres[1].center);
    for (double t : {0., 0.25, 0.5, 0.75, 1., 0.}) {
        const auto f = animate(t);
        // Project each center independently. The front pole faces the
        // camera exactly and gives an analytic distance to the emitter.
        for (const auto& b : f.spheres) {
            const Vec d = b.center - f.eye;
            const double scale = 14 / dot(d, f.forward);
            const double x = 0.5 + scale*dot(d, f.right)*3/32;
            const double y = 0.5 - scale*dot(d, f.up)/6;
            assert(0 < x && x < 1 && 0 < y && y < 1);
            const auto p = pixel(x,y,t);
            const Vec l = f.light - b.center + unit(d)*b.radius;
            assert(p.hit && p.color == b.metal.color && p.rough == b.metal.rough);
            assert(std::abs(p.v[2] - 1) < 1e-12);
            assert(std::abs(p.axis[2] + dot(unit(l), unit(d))) < 1e-12);
            assert(std::abs(p.radius - f.emitter/std::sqrt(dot(l,l))) < 1e-12);
        }

        std::set<Vec> colors, glints;
        int hits = 0, clipped = 0, grazing = 0;
        for (int y = 0; y < 54; ++y) {
            for (int x = 0; x < 96; ++x) {
                const auto p = pixel((x+0.5)/96, (y+0.5)/54, t);
                if (!p.hit) continue;
                ++hits;
                assert(std::abs(dot(p.v,p.v) - 1) < 1e-12 && p.v[2] > 0);
                assert(std::abs(dot(p.axis,p.axis) - 1) < 1e-12);
                assert(p.radius > 0 && p.radius < 1 && p.rough >= 0.1 && p.rough <= 1);
                for (double c : p.color) assert(std::isfinite(c) && c > 0);
                colors.insert(p.color);
                clipped += std::abs(p.axis[2]) < p.radius;
                grazing += p.v[2] < 0.1;
                // Is the mirror direction inside the emitter cap?
                const double mirror = 2*p.v[2]*p.axis[2] - dot(p.v,p.axis);
                if (mirror > std::sqrt(1 - p.radius*p.radius) && glints.insert(p.color).second)
                    assert(flux_native::evaluate(p.v, p.axis, p.radius, p.rough) > 0.05);
            }
        }
        assert(hits > 96*54/4 && hits < 96*54/2);
        assert(clipped > 0 && grazing > 0 && colors.size() == 3 && glints == colors);
    }
}
"""


def test_flux_scene(tmp_path):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("requires a C++17 compiler")
    binary = tmp_path / "scene"
    subprocess.run(
        [compiler, "-std=c++17", "-pedantic-errors", "-I", ROOT, "-x", "c++", "-", "-o", binary],
        input=DRIVER,
        text=True,
        check=True,
    )
    subprocess.run([binary], check=True)
