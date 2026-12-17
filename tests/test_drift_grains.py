"""Host regressions for the optional particle gust. No Blender required."""

import itertools
import runpy
from math import hypot
from random import getstate
from statistics import mean
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from leonardo.studio import drift_grains as gust
from leonardo.studio import dunes


def _flights(batch):
    return list(gust._flights(batch, dunes.ridge, dunes.height))


def test_standalone_import_and_repeatable_local_randomness():
    with patch.dict("sys.modules", bpy=None):
        worker = runpy.run_path(gust.__file__)
    assert callable(worker["build"])
    state = getstate()
    for batch in gust._BATCHES:
        assert _flights(batch) == _flights(batch)
    assert getstate() == state


@pytest.mark.parametrize("batch", gust._BATCHES, ids=lambda b: b.name)
def test_staggered_takeoff_three_dimensional_flight_and_landing(batch):
    grains = _flights(batch)
    assert len({int(p.start) for p in grains}) >= 10
    speeds, depths = [], []
    for p in grains:
        assert 46 <= p.start < p.start + p.duration <= 92
        assert (p.y, p.z) == dunes.ridge(p.x)
        assert gust._pose(p, 46) == (p.x, p.y, p.z, 0)
        x, y, z, scale = gust._pose(p, p.start + p.duration / 2)
        end_x, end_y, end_z, end_scale = gust._pose(p, 92)
        assert p.x > x > end_x
        assert scale > 0 and z > dunes.height(x, y)
        assert end_scale == 0 and end_z == pytest.approx(dunes.height(end_x, end_y))
        speeds.append((p.x - end_x) * 24 / p.duration)
        depths.append(y - dunes.ridge(x)[0])
    assert max(speeds) - min(speeds) > 0.5
    assert min(depths) < -0.08 and max(depths) > 0.08


def _project(x, y, z):
    # Pixel coordinates for the worker's locked 43 mm camera at 1280 x 720.
    dy, dz = 7 + y, z - 2.75
    k = 1280 * 43 / 36 / (7 * dy - 0.53 * dz)
    return 640 + k * x * hypot(7, 0.53), 360 - k * (0.53 * dy + 7 * dz)


def test_fine_projected_footprints_lift_from_a_broad_crest_then_thin_out():
    grains = [p for batch in gust._BATCHES for p in _flights(batch)]

    def measure(frame):
        points = iter(gust._vertices(grains, frame))
        areas, centers, gaps = [], [], []
        for a, b, c in zip(points, points, points):
            if a == b == c:
                continue
            (u, v), (s, t), (r, q) = (_project(*p) for p in (a, b, c))
            area = ((t - v) * (r - u) - (s - u) * (q - v)) / 2
            assert 0 < area < 6
            assert max(hypot(s - u, t - v), hypot(r - u, q - v)) < 4.6
            areas.append(area)
            centers.append((u + s + r) / 3)
            x = (a[0] + b[0] + c[0]) / 3
            gaps.append(_project(x, *dunes.ridge(x))[1] - (v + t + q) / 3)
        return sum(areas), centers, gaps

    early, before, _ = measure(54)
    peak, xs, gaps = measure(64)
    late, after, _ = measure(76)
    tail, _, _ = measure(86)
    assert 0 < tail < min(early, late) < max(early, late) < peak
    assert 20000 < peak < 35000 and len(xs) > 9000
    assert max(xs) - min(xs) > 0.65 * 1280
    assert mean(before) - mean(after) > 0.15 * 1280
    assert sum(0 < gap < 14 for gap in gaps) > 0.1 * len(gaps)
    assert sum(14 <= gap <= 144 for gap in gaps) > 0.65 * len(gaps)
    assert max(gaps) > 150


def test_build_only_links_four_bounded_animated_meshes_with_leftward_veil():
    linked = []
    scene = SimpleNamespace(collection=SimpleNamespace(objects=SimpleNamespace(link=linked.append)))
    bpy = MagicMock()
    bpy.data.meshes.new.side_effect = lambda name: MagicMock(name=name)
    bpy.data.materials.new.side_effect = lambda name: MagicMock(name=name)

    def make_object(name, mesh):
        obj = MagicMock(data=mesh)
        obj.poses = {}
        obj.visibility = {}

        def shape_key(name, from_mix):
            assert not from_mix
            key = MagicMock()
            key.values = {}
            key.keyframe_insert.side_effect = lambda path, frame: key.values.update(
                {frame: getattr(key, path)}
            )
            obj.poses[name] = key
            return key

        obj.shape_key_add.side_effect = shape_key
        obj.keyframe_insert.side_effect = lambda path, frame: obj.visibility.update(
            {frame: getattr(obj, path)}
        )
        return obj

    bpy.data.objects.new.side_effect = make_object
    with patch.dict("sys.modules", bpy=bpy):
        objects = gust.build(scene, dunes.ridge, dunes.height)
    assert linked == objects and len(objects) == 4
    names = ["Gust.Feather", "Gust.Veil", "Gust.Spindrift", "Gust.Grains"]
    for factory in (bpy.data.meshes, bpy.data.objects):
        assert [call.args[0] for call in factory.new.call_args_list] == names
    total = 0
    for obj in objects:
        assert obj.visibility == {1: True, 46: False, 92: True}
        assert not obj.visible_shadow and not obj.visible_diffuse and not obj.visible_glossy
        vertices, edges, faces = obj.data.from_pydata.call_args.args
        total += len(vertices)
        assert not edges and len(vertices) == 3 * len(faces)
        assert [i for face in faces for i in face] == list(range(len(vertices)))
        assert len(obj.poses) == 24 and "Basis" in obj.poses
        for f in range(46, 93, 2):
            if f == 64:
                continue
            key = obj.poses[f"Frame {f}"]
            assert key.values == {f - 2: 0, f: 1, f + 2: 0}
            attr, coords = key.data.foreach_set.call_args.args
            assert attr == "co" and len(coords) == 3 * len(vertices)
            if f in (46, 92):
                assert coords[::9] == coords[3::9] == coords[6::9]
    assert 30000 <= total <= 35000

    def mean_x(frame):
        key = objects[1].poses[f"Frame {frame}"]
        return mean(key.data.foreach_set.call_args.args[1][::3])

    # Frame 55 lies halfway between two keys. Even the later pose must
    # remain to the right of frame 70, including inactive vertices.
    assert mean_x(54) > mean_x(56) > mean_x(70) + 0.65


def test_finer_dust_preserves_expected_footprint():
    for batch in gust._BATCHES:
        original, large = gust._cloud(batch, dunes.ridge, dunes.height, False)
        dense, small = gust._cloud(batch, dunes.ridge, dunes.height, True)
        assert original == batch
        assert dense.count == len(small) == 4 * len(large)
        assert max(p.size for p in small) <= 0.60
        assert dense.color[0] < original.color[0]
        assert sum(p.size**2 for p in small) == pytest.approx(
            sum(p.size**2 for p in large), rel=0.04
        )


def test_fine_terrain_retains_ridge_and_reduces_relief():
    for x in (-1.7, -0.15, 0.44, 1.5):
        y, z = dunes.ridge(x)
        assert dunes.height(x, y, fine=True) == z
    points = [n / 1000 for n in range(-1500, 1501)]
    a = [dunes._ripples(x, 1) for x in points]
    b = [dunes._ripples(x, 1, True) for x in points]
    assert 0 < sum(v * v for v in b) < 0.32 * sum(v * v for v in a)

    def crossings(values):
        return sum(x * y < 0 for x, y in itertools.pairwise(values))

    assert crossings(b) > crossings(a)
