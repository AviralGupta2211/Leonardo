"""Numerical checks for the header-only GGX cap integrator."""

import math
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.flux_reference import integrate

ROOT = Path(__file__).resolve().parents[1]
NORMAL = (0.0, 0.0, 1.0)
DRIVER = r"""
#include "experiments/flux_native.h"
#include <iomanip>
#include <iostream>

int main() {
    std::array<double, 3> v, axis;
    double radius, rough;
    int order;
    std::cout << std::setprecision(17);
    while (std::cin >> v[0] >> v[1] >> v[2] >> axis[0] >> axis[1] >> axis[2]
                    >> radius >> rough >> order) {
        try {
            double value = order == -1 ? flux_native::evaluate(v, axis, radius, rough)
                                       : flux_native::evaluate(v, axis, radius, rough, order);
            std::cout << value << '\n';
        } catch (const std::invalid_argument&) {
            std::cout << "invalid\n";
        }
    }
}
"""


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("requires a C++17 compiler")
    binary = tmp_path_factory.mktemp("flux") / "evaluate"
    subprocess.run(
        [
            compiler,
            "-std=c++17",
            "-pedantic-errors",
            "-O2",
            "-I",
            ROOT,
            "-x",
            "c++",
            "-",
            "-o",
            binary,
        ],
        input=DRIVER,
        text=True,
        check=True,
    )

    def evaluate(cases, order=-1):
        rows = [" ".join(map(str, (*v, *a, r, rough, order))) for v, a, r, rough in cases]
        result = subprocess.run(
            [binary], input="\n".join(rows), text=True, capture_output=True, check=True
        )
        return [None if s == "invalid" else float(s) for s in result.stdout.splitlines()]

    return evaluate


def direction(tilt, phi=0):
    t, p = map(math.radians, (tilt, phi))
    return math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t)


def test_cap_integral(native):
    cases = [
        (direction(-83), direction(84, 0.22), 0.009, 0.1),  # off-center glint
        (direction(-88), direction(90), 0.05, 0.1),  # clipped glint
        (direction(-85), direction(85), 0.05, 0.1),
        ((-1, 0, 1e-12), (math.sqrt(0.75), 0.5, 0), 0.5, 0.1),  # grazing rim
        (direction(-88), direction(90, 5), 0.07, 0.1),  # short arcs outside the peak
        (direction(-30), direction(10, 179), 0.3, 0.6),  # pole and azimuth seam
        (direction(71, 62), direction(95, 247), 0.15, 0.35),
        (NORMAL, (0.8, 0, -0.6), 0.600000001, 0.3),  # thin crescent
        (NORMAL, (0.8, 0, -0.6), 0.5, 0.3),
        (NORMAL, NORMAL, 1e-10, 0.1),
        ((0, 0, 1.00000001), direction(40), 0.2, 0.5),
    ]
    expected = [integrate(*case) for case in cases]
    for order in (-1, 21):
        assert native(cases, order) == pytest.approx(expected, rel=2e-11, abs=0)


def test_uniform_ndf(native):
    # For roughness one, integrate 2 mu / (1 + mu) from the rim to the pole.
    c = 0.6
    exact = 2 * (1 - c - math.log(2 / (1 + c))) / 1.6
    assert native([((0.8, 0, 0.6), NORMAL, 0.8, 1)]) == pytest.approx([exact], rel=1e-13)


def test_invalid_inputs(native):
    cases = [
        ((1, 0, 0), NORMAL, 0.5, 0.2),
        (NORMAL, (0, 0, 0.99), 0.5, 0.2),
        (NORMAL, NORMAL, 1, 0.2),
        (NORMAL, NORMAL, 0.5, 0.09),
    ]
    assert native(cases) == [None] * len(cases)
    assert native([(NORMAL, NORMAL, 0.5, 0.2)], order=0) == [None]
