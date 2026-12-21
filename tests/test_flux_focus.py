"""CPU-only float32 proposal against the adaptive double solid-angle integral."""

import math
import shutil
import subprocess
from pathlib import Path
from statistics import quantiles

import pytest

from tests.test_flux_eval import SHIM, case

HERE = Path(__file__).resolve().parents[1] / "experiments"
HEADERS = '#include <cstdlib>\n#include "flux_scene.h"\n#include "flux_native.h"\n'
DRIVER = r"""
float3 narrow(const std::array<double, 3>& v) {
    return {float(v[0]), float(v[1]), float(v[2])};
}

void check(const flux_scene::Sample& s) {
    double ref = flux_native::evaluate(s.v, s.axis, s.radius, s.rough);
    std::feclearexcept(FE_ALL_EXCEPT);
    for (uint n : {2, 4, 8, 16}) {
        float value = flux_eval(narrow(s.v), narrow(s.axis), s.radius, s.rough, n);
        if (!(value >= 0 && value <= 1) ||
            std::fetestexcept(FE_INVALID | FE_DIVBYZERO | FE_OVERFLOW)) std::exit(2);
        printf("%.12g%c", std::abs(value - ref), n == 16 ? '\n' : ' ');
    }
}

int main(int argc, char**) {
    if (argc > 1) {
        // Frame 48, centered on foreground sample 62222 (one-based).
        for (int y = 234; y <= 246; ++y)
            for (int x = 330; x <= 354; ++x) {
                auto s = flux_scene::pixel((x + 0.5)/640, (y + 0.5)/360, 47.0/95);
                if (!s.hit) return 1;
                check(s);
            }
        return 0;
    }
    flux_scene::Sample s{};
    while (scanf("%lf%lf%lf%lf%lf%lf%lf%lf", &s.v[0], &s.v[1], &s.v[2],
                 &s.axis[0], &s.axis[1], &s.axis[2], &s.radius, &s.rough) == 8)
        check(s);
}
"""


@pytest.fixture(scope="module")
def errors(tmp_path_factory):
    compiler = shutil.which("clang++")
    if not compiler:
        pytest.skip("requires Clang vector extensions")
    binary = tmp_path_factory.mktemp("flux_focus") / "check"
    source = (HERE / "flux_focus.metal").read_text().removeprefix("#include <metal_stdlib>")
    subprocess.run(
        [
            compiler,
            "-std=c++17",
            "-O2",
            "-ffp-model=strict",
            "-I",
            HERE,
            "-x",
            "c++",
            "-",
            "-o",
            binary,
        ],
        input=HEADERS + SHIM + source + DRIVER,
        text=True,
        check=True,
    )

    def run(cases=None):
        command = [binary, "scene"] if cases is None else [binary]
        data = "".join(
            " ".join(map(str, (*v, *axis, r, rough))) + "\n" for v, axis, r, rough in cases or ()
        )
        result = subprocess.check_output(command, input=data, text=True)
        rows = [tuple(map(float, row.split())) for row in result.splitlines()]
        assert len(rows) == (13 * 25 if cases is None else len(cases))
        return list(zip(*rows, strict=True))

    return run


def test_frame_48_neighborhood(errors):
    _, four, eight, sixteen = errors()
    assert eight[len(eight) // 2] < 3e-5
    assert max(four) < 0.004
    assert max(eight) < 1e-4
    assert max(sixteen) < 3e-6


def test_pole_crossings(errors):
    # Construct the radius from a point on the mirror meridian. Move
    # the view to either side of it by a few GGX widths, keeping the cap fixed.
    cases = []
    for view, tilt in [(12, 4), (26, 18), (48, 9), (65, 20)]:
        for azimuth in (91, 110, 140, 170, 180):
            v, axis, _, _ = case(view, tilt, azimuth, 0, 1)
            cosine = -v[0] * axis[0] + v[2] * axis[2]
            radius = math.sqrt(1 - cosine**2)
            for rough in (0.1, 0.16, 0.22):
                for shift in (-2, -0.5, 0, 0.5, 2):
                    angle = view + math.degrees(shift * 2 * rough**2)
                    cases.append(case(angle, tilt, azimuth, radius, rough))
    _, four, eight, sixteen = errors(cases)
    assert max(four) < 0.01
    assert quantiles(eight, n=100, method="inclusive")[-1] < 2e-4
    assert max(eight) < 4e-4
    assert max(sixteen) < 5e-5


def test_pole_near_misses(errors):
    cases = [
        case(view, tilt, azimuth, math.sin(math.radians(tilt - miss)), rough)
        for view in (0, 0.25, 1, 3)
        for tilt in (10, 35, 70)
        for miss in (0.2, 0.75, 2)
        for azimuth in (95, 145, 180)
        for rough in (0.1, 0.18)
    ]
    _, _, eight, sixteen = errors(cases)
    assert max(eight) < 4e-4
    assert max(sixteen) < 5e-5
