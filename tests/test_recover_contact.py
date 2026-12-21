"""Regression cases found by independent geometric review."""

import math
import struct

import pytest

from experiments.recover_fit import fit
from experiments.recover_verify import verify


def crossing_sleeve():
    # Two nonadjacent rings still clear one another at their nominal radii.
    # Moving neighboring samples along a facet normal closes the apothem gap.
    n, e, r = 192, 9e-7, 0.0004
    s = r + 2.00012 * e
    profile = [(r, -1), (s, -1), (s, 0), (s, 1), (r, 1), (r, 0)]
    vertices, faces = [], []
    for ring, (radius, z) in enumerate(profile):
        a = ring * n
        b = (ring + 1) % len(profile) * n
        for j in range(n):
            angle = math.tau * j / n
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), z))
            k = (j + 1) % n
            faces.append([a + j, a + k, b + k, b + j])
    for idx, sign in [(2, -1), (5, 1)]:
        for j in range(12, 192, 48):
            angle = math.tau * (j + 0.5) / n
            delta = e * sign * (-1) ** (j // 48)
            for k in (j, j + 1):
                x, y, z = vertices[idx * n + k]
                vertices[idx * n + k] = (
                    x + delta * math.cos(angle),
                    y + delta * math.sin(angle),
                    z,
                )
    vertices = [struct.unpack("fff", struct.pack("fff", *v)) for v in vertices]
    return vertices, faces, profile


def test_facets_cross_despite_radial_fit():
    v, f, p = crossing_sleeve()
    with pytest.raises(ValueError):
        fit(v, f)
    form = {"center": [0, 0, 0], "q": [1, 0, 0, 0], "profile": p, "sectors": 192, "max_error": 1e-6}
    with pytest.raises(ValueError, match="unresolved band|wall clearance"):
        verify(v, f, form)


def test_axis_cannot_join_disconnected_shells():
    profile = [[0, 0], [3, 0], [3, 4], [0, 4], [0, 3], [2, 3], [2, 1], [0, 1]]
    with pytest.raises(ValueError, match="disconnected"):
        verify([], [], {"profile": profile})
