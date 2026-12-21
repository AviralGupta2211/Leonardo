"""Run the scalar Metal emitter response as float32 C++ on the CPU."""

import math
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.flux_reference import integrate
from experiments.lathe_disc import CASES

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "flux_eval.metal"
N = (0, 0, 1)

SHIM = r"""
#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstdio>
namespace metal {
using uint = unsigned;
using float2 = float __attribute__((ext_vector_type(2)));
using float3 = float __attribute__((ext_vector_type(3)));
using std::abs, std::atan2, std::clamp, std::max, std::min, std::sqrt;
float dot(float2 a, float2 b) { return a.x*b.x + a.y*b.y; }
}
#define constant constexpr
#define float2(...) float2{__VA_ARGS__}
"""

DRIVER = r"""
int main() {
    float vx, vy, vz, x, y, z, r, rough;
    while (scanf("%f%f%f%f%f%f%f%f", &vx,&vy,&vz,&x,&y,&z,&r,&rough) == 8) {
        std::feclearexcept(FE_ALL_EXCEPT);
        for (uint n = 2; n <= 16; n *= 2) {
            float value = flux_eval(float3{vx,vy,vz}, float3{x,y,z}, r, rough, n);
            if (std::fetestexcept(FE_INVALID | FE_DIVBYZERO | FE_OVERFLOW)) return 1;
            printf("%.9g%c", value, n == 16 ? '\n' : ' ');
        }
    }
}
"""


def build(tmp_path):
    binary = tmp_path / "flux_eval"
    source = SOURCE.read_text().removeprefix("#include <metal_stdlib>")
    subprocess.run(
        ["clang++", "-std=c++17", "-O2", "-ffp-model=strict", "-x", "c++", "-", "-o", str(binary)],
        input=SHIM + source + DRIVER,
        text=True,
        check=True,
    )

    def run(cases):
        data = "".join(
            " ".join(map(str, (*v, *axis, r, rough))) + "\n" for v, axis, r, rough in cases
        )
        result = subprocess.run([binary], input=data, text=True, capture_output=True, check=True)
        return [tuple(map(float, row.split())) for row in result.stdout.splitlines()]

    return run


def case(view, tilt, azimuth, radius, rough):
    v, t, p = map(math.radians, (view, tilt, azimuth))
    axis = (math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t))
    return (-math.sin(v), 0, math.cos(v)), axis, radius, rough


@pytest.fixture(scope="module")
def evaluate(tmp_path_factory):
    if not shutil.which("clang++"):
        pytest.skip("requires Clang vector extensions")
    return build(tmp_path_factory.mktemp("flux_eval"))


def test_public_examples(evaluate):
    cases = [case(*args) for args in CASES.values()]
    for args, row in zip(cases, evaluate(cases), strict=True):
        expected = integrate(*args)
        for got, tolerance in zip(row, (0.05, 0.002, 0.0004, 2e-5), strict=True):
            assert got == pytest.approx(expected, rel=tolerance, abs=0), args


def test_rim_and_horizon(evaluate):
    cases = [
        case(30, 10, 179, 0.3, 0.6),  # complete rings and azimuth seam
        case(88, 90, 0, 0.05, 0.1),
        case(89.99, 90, 1, 0.04, 0.1),
        case(89.995, 90.215, 0.857, 0.01694, 0.1),  # clipped glint
        case(88, 130, 13, 0.7, 0.45),
        case(85, 85, 170, 0.21, 0.1),
        case(89, 89, 0, 0.8, 0.1),
        case(89, 80, 10, 0.17, 0.1),  # near miss
        case(85, 85, 5, 0.086, 0.1),  # glint outside the meridian
    ]
    errors = [0.0] * 4
    for args, row in zip(cases, evaluate(cases), strict=True):
        expected = integrate(*args)
        for i, value in enumerate(row):
            assert 0 <= value <= 1
            errors[i] += abs(value - expected)
        assert row[1] == pytest.approx(expected, abs=0.005)
        assert row[3] == pytest.approx(expected, rel=5e-4, abs=0)
    assert errors[1] < 0.25 * errors[0]
    assert errors[3] < errors[2] < errors[1]


def test_uniform_hemisphere(evaluate):
    # D = 1/pi. The remaining height integral is that of 2 mu / (1 + mu).
    cases = [((-math.sqrt(1 - w * w), 0, w), N, 1, 1) for w in (0, 1e-12, 0.1, 1)]
    for (v, *_), row in zip(cases, evaluate(cases), strict=True):
        expected = 2 * (1 - math.log(2)) / (1 + v[2])
        for got, tolerance in zip(row, (0.005, 3e-4, 1e-6, 1e-6), strict=True):
            assert got == pytest.approx(expected, rel=tolerance)


def test_empty_and_grazing(evaluate):
    v = (-1, 0, 0)
    empty = [(v, N, 0, 0.1), (N, (0.8, 0, -0.6), 0.6, 0.4), (v, (0, 0, -1), 1, 1)]
    assert evaluate(empty) == [(0, 0, 0, 0)] * len(empty)
    visible = [
        (v, (1, 0, 0), 0.8, 0.1),
        (v, (math.sqrt(0.75), 0.5, 0), 0.5, 0.1),
        (v, N, 1, 0.1),
        (N, (0.8, 0, -0.6), 0.6000001, 0.3),
    ]
    for row in evaluate(visible):
        assert all(0 < x <= 1 for x in row)
    # A tiny half cap has G1(l) ~ 2 l.z / alpha.
    r, a = 1e-10, 0.3**2
    expected = 4 * a * r**3 / (3 * math.pi * (1 + a * a) ** 2)
    (row,) = evaluate([(N, (1, 0, 0), r, 0.3)])
    assert row[-1] == pytest.approx(expected, rel=2e-6, abs=0)


def test_in_plane_symmetry(evaluate):
    v, axis, r, rough = case(85, 90, 2, 0.12, 0.2)
    values = evaluate(
        [
            (v, axis, r, rough),
            ((0, v[0], v[2]), (-axis[1], axis[0], axis[2]), r, rough),
            (v, (axis[0], -axis[1], axis[2]), r, rough),
        ]
    )
    assert values[0] == values[1] == values[2]
