"""Animation and camera contracts across the shutter, independent of bpy."""

import math
from itertools import pairwise
from types import SimpleNamespace

import pytest

from experiments.after_rain import flight, leaf, planform, runoff, setpiece


def test_stroke_clock():
    ticks = list(flight.ticks())
    assert min(ticks) < 1 and 240 < max(ticks)
    assert all(a < b for a, b in pairwise(ticks))
    assert all(b - a == 0.25 for a, b in pairwise(ticks) if a >= 171)
    for t in ticks:
        for side in (-1, 1):
            shape = flight.shape(t, side)
            assert -36 < shape.angle <= 86
            keys = planform.weights(shape)
            assert len(keys) == 9 and max(map(abs, keys)) <= 1
        p, r = flight.ascent(t)
        if t <= 181:
            assert p == (0, 0, 11) and r == (0, 0, 0)
        else:
            assert p[2] > 11
    assert flight.stroke(145, -1) < 20 < flight.stroke(100, 1)
    with pytest.raises(ValueError, match="wing side"):
        flight.stroke(1, 0)
    with pytest.raises(ValueError):
        planform.weights(SimpleNamespace(bend=12.1, cup=0, twist=0))
    with pytest.raises(ValueError):
        flight.ramp(7, 2, 2)


def test_edits_and_handles():
    from experiments.after_rain import vse

    assert tuple(range(1, 241)) == tuple(f for a, b, _ in flight.SHOTS for f in range(a, b + 1))
    assert sum(len(flight.frames(i)) for i in range(1, 5)) == 264
    for i, (shot, row) in enumerate(zip(flight.SHOTS, vse.layout(vse.STARTS)[:-1], strict=True), 1):
        assert row[0].endswith(shot[2])
        assert (row[5], row[6]) == (shot[0], shot[1] + 1)
        assert flight.frames(i) == range(row[3], row[4])
        for f in flight.frames(i):
            p, at, aim, span, roll, fstop = setpiece.lens(i, f)
            assert all(map(math.isfinite, (*p, *at, *aim, span, roll, fstop)))
            assert min(span, fstop) > 0 and math.dist(p, at) > 1


def test_pin_uses_furthest_fold():
    vertices = leaf._blade().points
    contact = runoff.contact(vertices)
    assert contact in vertices and contact[1] == 36
    assert contact[2] < -7.3
    assert contact[2] < -6.94 - 0.1  # Former hand-placed pin sat inside the sheet.
    assert 0 < runoff.CLEARANCE < 0.01
    assert runoff.contact([(-3.0, 1.0, -35.0), (2.0, 5.0, -1.0), (1.0, 5.0, -2.0)]) == (1, 5, -2)


@pytest.mark.parametrize("t", (0, 0.1, 0.5, 0.999, 1))
def test_centroid_by_tetrahedra(t):
    np = pytest.importorskip("numpy")
    v = np.asarray(list(runoff.points(t))) / runoff.RADIUS
    tri = []
    for face in runoff.faces(40):
        for j in range(1, len(face) - 1):
            tri.append((face[0], face[j], face[j + 1]))
    vertices = v[tri]
    a, b, c = vertices.transpose(1, 0, 2)
    mass = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6
    assert mass.sum() > 0
    observed = np.average(vertices.sum(axis=1) / 4, weights=mass, axis=0)
    assert observed == pytest.approx([0, 0, runoff.centre(runoff.shape(t))], abs=1e-12)
    if t == 1:
        # The previous origin-based animation ignored a visible centroid shift.
        assert observed[2] * runoff.RADIUS > 0.26


def test_first_motion_retracts_neck_under_gravity():
    def tip(dt):
        return runoff.body(224 + dt)[3] - 4905 * (dt / 114) ** 2

    assert all(tip(i / 64) < tip((i - 1) / 64) for i in range(1, 65))


def test_constant_volume_keys_and_balanced_pole():
    for i in range(1, 240 * 8):
        f = i / 8
        e, z, xy, length = runoff.body(f)
        profile = runoff.shape(e)
        assert 0 <= e <= 1 and z > 0 and xy > 0
        assert z * xy**2 * runoff.volume(profile) == pytest.approx(runoff.BASE, abs=1e-12)
        assert length == pytest.approx(runoff.RADIUS * z * (profile[0][0] - runoff.centre(profile)))
