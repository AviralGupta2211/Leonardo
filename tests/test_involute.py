"""Geometric checks independent of rendering and transmission assembly."""

from math import acos, atan2, cos, dist, hypot, pi, radians, remainder, tan, tau

import pytest

from leonardo.involute import profile

MODULE = 0.04
GRID = (18, 19, 20, 25, 30, 41, 42, 43, 50, 60, 73, 84)
TOL = 1e-12


@pytest.mark.parametrize("teeth", range(18, 85))
def test_ccw_outline_and_arc_centers(teeth):
    points = profile(teeth, MODULE)
    pitch = MODULE * teeth / 2
    root, tip = pitch - 1.25 * MODULE, pitch + MODULE
    peaks, gaps = [], []
    area2 = 0.0
    for (x, y), (u, v) in zip(points, points[1:] + points[:1]):
        assert dist((x, y), (u, v)) > TOL
        cross = x * v - y * u
        assert cross >= -TOL  # Radial segments can have zero sweep.
        area2 += cross
        radius = hypot(x, y)
        assert root - TOL <= radius <= tip + TOL
        index = atan2(y, x) * teeth / tau
        if abs(index - round(index)) < TOL and abs(radius - tip) < TOL:
            peaks.append(round(index) % teeth)
        if abs(index - round(index - 0.5) - 0.5) < TOL and abs(radius - root) < TOL:
            gaps.append(round(index - 0.5) % teeth)
    assert area2 > 0
    assert peaks == gaps == list(range(teeth))


@pytest.mark.parametrize("teeth", GRID)
def test_flanks_and_arc_spans(teeth):
    pitch = MODULE * teeth / 2
    root, tip = pitch - 1.25 * MODULE, pitch + MODULE
    pressure = radians(20)
    base = pitch * cos(pressure)
    thickness = (pi / 2 - 0.045) * MODULE

    def expected_angle(radius):
        alpha = acos(min(1, base / radius))
        return thickness / (2 * pitch) + tan(pressure) - pressure - (tan(alpha) - alpha)

    # Fold all teeth onto the +X tooth. Measure both ends of each circular arc.
    tips, roots, pitches = [], [], []
    flank_samples = 0
    for x, y in profile(teeth, MODULE):
        radius = hypot(x, y)
        angle = remainder(atan2(y, x), tau / teeth)
        if abs(radius - tip) < TOL:
            tips.append(angle)
        elif abs(radius - root) < TOL:
            roots.append(abs(angle))
        else:
            assert abs(abs(angle) - expected_angle(radius)) < TOL
            flank_samples += 1
            if abs(radius - pitch) < TOL:
                pitches.append(angle)

    assert flank_samples >= 2 * teeth * 12
    assert len(pitches) == 2 * teeth
    assert pitch * (max(pitches) - min(pitches)) == pytest.approx(thickness, abs=TOL)
    assert min(tips) == pytest.approx(-expected_angle(tip), abs=TOL)
    assert max(tips) == pytest.approx(expected_angle(tip), abs=TOL)
    assert min(roots) == pytest.approx(expected_angle(root), abs=TOL)
    assert max(roots) == pytest.approx(pi / teeth, abs=TOL)


@pytest.mark.parametrize("teeth", (18, 41, 42, 84))
def test_module_scales_the_entire_outline(teeth):
    for small, large in zip(profile(teeth, MODULE), profile(teeth, 1.0), strict=True):
        assert dist(small, [v * MODULE for v in large]) < TOL


@pytest.mark.parametrize("teeth, module", [(17, MODULE), (85, MODULE), (20, 0), (20, float("nan"))])
def test_invalid_dimensions(teeth, module):
    with pytest.raises(ValueError):
        profile(teeth, module)
