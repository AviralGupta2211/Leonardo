"""Inspect the generated mesh arrays without a scene runtime."""

import importlib.util
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def metal(monkeypatch):
    name = Path(__file__).resolve().parents[1] / "experiments/contact_film/metal.py"
    spec = importlib.util.spec_from_file_location("metal", name)
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as isolated:
        isolated.setitem(sys.modules, "bpy", SimpleNamespace())
        isolated.setitem(sys.modules, "mathutils", SimpleNamespace(Vector=tuple))
        spec.loader.exec_module(module)
    module.make = lambda _, points, faces, *args, **kw: (points, faces)
    return module


def test_groove_cannot_fold_the_outer_bevel(metal):
    points, faces = metal.ring(
        None, "Coining", None, 4.13, 4.947, 0.437, 0.478, 0.066, n=1024, flutes=128, depth=0.089
    )
    assert len(points) == len(faces) == 1024 * 14
    for i in range(1024):
        row = points[i * 14 : (i + 1) * 14]
        radii = [math.hypot(x, y) for x, y, _ in row]
        cut = 0.089 * (0.5 - 0.5 * math.cos(math.tau * i / 8))
        assert radii[6] == pytest.approx(4.947 - 1.8 * 0.066 - cut)
        assert radii[5] > radii[6] > radii[7] > radii[8]
        # Each coplanar top triangle has a positive signed projected area.
        for j in (5, 6, 7):
            a, b, c, d = [points[v] for v in faces[i * 14 + j]]
            for p, q, r in ((a, b, c), (a, c, d)):
                assert (q[0] - p[0]) * (r[1] - p[1]) > (r[0] - p[0]) * (q[1] - p[1])
    # A uniformly thinned rim is also a broken result.
    assert max(p[0] for p in points) == pytest.approx(4.947)


@pytest.mark.parametrize("depth,flutes", [(0.61, 128), (-0.1, 128), (0.089, 257)])
def test_refuse_through_cuts_and_undersampling(metal, depth, flutes):
    with pytest.raises(ValueError, match="flute"):
        metal.ring(
            None, "Test", None, 4.13, 4.947, 0.437, 0.478, 0.066, n=1024, flutes=flutes, depth=depth
        )
