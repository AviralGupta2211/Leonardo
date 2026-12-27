"""Project the actual blade geometry without a Blender installation."""

from collections import Counter
from itertools import combinations, pairwise
from math import cos, hypot, radians, sin

from experiments.iris import diaphragm as iris


def test_motion_and_stops():
    stops = ((1, 0.68), (126, 1), (142, 1), (168, 0), (177, 0), (192, 1), (235, 0.6), (360, 0.6))
    for (start, a), (end, b) in pairwise(stops):
        samples = [iris.aperture(i / 4) for i in range(start * 4, end * 4 + 1)]
        assert samples[0] == a and samples[-1] == b
        assert samples == sorted(samples, reverse=b < a)
    assert iris._swing(0) - iris._swing(1) > radians(25)
    for i in range(9):
        _, phase = iris._pivot(i)
        keys = iris._keyframes(phase)
        assert len(keys) == 360
        assert all(keys[f - 1] == phase + iris._swing(value) for f, value in stops)


def test_closed_solid_and_mechanical_envelope():
    vertices, faces, slots = iris._blade_mesh()
    assert len(slots) == len(faces) and set(slots) == {0, 1}
    edges = Counter((a, b) for face in faces for a, b in zip(face, face[1:] + face[:1]))
    assert all(a != b and n == edges[b, a] == 1 for (a, b), n in edges.items())
    # The polished facets must face the glass, even with backface culling.
    for face, slot in zip(faces, slots, strict=True):
        if slot == 1:
            (x, y, _), (u, v, _), (s, t, _) = (vertices[j] for j in face[:3])
            assert (u - x) * (t - y) > (v - y) * (s - x)
    pivots = [iris._pivot(i)[0] for i in range(9)]
    assert len(set(pivots)) == 9 and iris._COUNT == 9
    assert all(20 < hypot(x, y) < 32 for x, y, _ in pivots)
    # Rotation symmetry makes one leaf sufficient for cylinder clearance.
    px, py, pz = pivots[0]
    assert max(abs(z + pz) for _, _, z in vertices) < 0.7
    for angle in iris._keyframes(0):
        c, s = cos(angle), sin(angle)
        assert max(hypot(px + c * x - s * y, py + s * x + c * y) for x, y, _ in vertices) < 32


def _outline(vertices, index, swing):
    # Inner and outer wall vertices shifted vertically to the sheet midplane.
    (px, py, pz), phase = iris._pivot(index)
    c, s = cos(phase + swing), sin(phase + swing)
    return [
        (px + c * x - s * y, py + s * x + c * y, pz + z + offset)
        for wall, offset in ((vertices[::9], 0.010), (vertices[5::9][::-1], -0.008))
        for x, y, z in wall
    ]


def _spans(outline, ray):
    """Intersect a positive ray with a solid footprint, retaining depth at each hit."""
    c, s = cos(ray), sin(ray)
    x0, y0, z0 = outline[-1]
    side = c * y0 - s * x0
    hits = []
    for x, y, z in outline:
        new_side = c * y - s * x
        if (side < 0) != (new_side < 0):
            t = side / (side - new_side)
            r = c * (x0 + t * (x - x0)) + s * (y0 + t * (y - y0))
            if r > 0:
                hits.append((r, z0 + t * (z - z0)))
        x0, y0, z0, side = x, y, z, new_side
    hits.sort()
    return zip(hits[::2], hits[1::2], strict=True)


def _depth(span, radius):
    (a, start), (b, end) = span
    return start + (end - start) * (radius - a) / (b - a)


def test_clear_aperture_coverage_and_layer_separation():
    vertices, _, _ = iris._blade_mesh()
    for step in range(25):
        opening = step / 24
        radius = 4.25 + opening * (16 - 4.25)
        leaves = [_outline(vertices, i, iris._swing(opening)) for i in range(9)]
        inner = []
        # One 40-degree period samples all nine leaves, including the wraparound seam.
        for sample in range(80):
            ray = radians(sample / 2)
            spans = sorted(span for leaf in leaves for span in _spans(leaf, ray))
            covered = spans[0][0][0]
            inner.append(covered)
            for (start, _), (end, _) in spans:
                if covered >= 20.2:
                    break
                assert start <= covered
                covered = max(covered, end)
            assert covered >= 20.2
            assert sum(a <= 19.8 <= b for (a, _), (b, _) in spans) >= 2

            # Depth varies linearly. Test both ends of each overlap for a
            # consistent order and clearance beyond the 0.040 mm thickness.
            for a, b in combinations(spans, 2):
                lo = max(a[0][0], b[0][0])
                hi = min(a[1][0], b[1][0])
                if lo < hi:
                    gaps = [_depth(a, r) - _depth(b, r) for r in (lo, hi)]
                    assert min(gaps) > 0.050 or max(gaps) < -0.050
        assert abs(min(inner) - radius) < 0.002
        assert max(inner) <= radius * 1.06
