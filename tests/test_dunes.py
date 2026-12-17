"""Host-only geometric, lighting and worker checks for the red dune."""

import sys
from bisect import bisect_right
from collections import defaultdict
from importlib import import_module
from itertools import groupby, pairwise
from math import hypot
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from leonardo.studio import dunes


def _project(x, y, z):
    """Locked 43 mm camera, in frame units from the image centre."""
    dy, dz = y + 7, z - 2.75
    scale = (43 / 36) / (7 * dy - 0.53 * dz)
    return x * hypot(7, 0.53) * scale, (0.53 * dy + 7 * dz) * scale * 16 / 9


def test_crest_is_the_gust_origin_and_a_sharp_divide():
    assert dunes.ridge(-3)[1] == pytest.approx(1.30, abs=0.04)
    assert dunes.ridge(3)[1] == pytest.approx(3.10, abs=0.04)
    ys = []
    for i in range(-150, 151):
        x = i / 50
        y, z = dunes.ridge(x)
        ys.append(y)
        assert abs(z - (2.18 + 0.30 * x)) < 0.05
        assert dunes.height(x, y) == z
        assert 0.38 < (z - dunes.height(x, y - 0.001)) * 1000 < 0.48
        assert 0.50 < (z - dunes.height(x, y + 0.001)) * 1000 < 0.60
        assert z > dunes.height(x, y - 1) > dunes.height(x, y - 2)
        assert z - dunes.height(x, y - 1) > dunes.height(x, y - 1) - dunes.height(x, y - 2)
    assert -0.13 < min(ys) < -0.05 < 0.05 < max(ys) < 0.13


def _profile(depth):
    result = []
    for i in range(-1600, 1601):
        x = i / 1000
        y, z = dunes.ridge(x)
        result.append(dunes.height(x, y - depth) - z)
    return result


def test_ripples_are_oblique_irregular_and_steeper_on_the_left():
    profile = _profile(0.25)
    nearer = _profile(0.30)
    peaks = [i for i in range(1, len(profile) - 1) if profile[i - 1] < profile[i] > profile[i + 1]]
    assert 23 <= len(peaks) <= 31
    periods = [b - a for a, b in pairwise(peaks)]
    assert 80 < min(periods) and max(periods) < 170
    assert max(periods) - min(periods) > 20
    for a, b in pairwise(peaks):
        trough = min(range(a, b), key=profile.__getitem__)
        assert 0.003 < profile[b] - profile[trough] < 0.011
        assert b - trough < 0.45 * (b - a)
        shifted = max(range(b - 50, b), key=nearer.__getitem__)
        assert 10 < b - shifted < 45


def _ripple_profile(depth):
    # Sample every 5 mm. Subtract the chord across 10 cm to remove the
    # broad shoulder and swales without relying on the wave generator.
    p = _profile(depth)[::5]
    return [h - (a + b) / 2 for a, h, b in zip(p, p[10:], p[20:])]


def test_ripple_crests_begin_and_end_inside_the_apron():
    def peaks(depth):
        p = _ripple_profile(depth)
        return [i for i in range(1, len(p) - 1) if p[i - 1] < p[i] > p[i + 1]]

    def unmatched(row, adjacent):
        # Allow 40 mm of bending per 25 mm mesh row. Ignore outermost
        # peaks so fronts drifting across the sample edges never count.
        return sum(min(abs(i - j) for j in adjacent) > 8 for i in row[1:-1])

    starts = ends = 0
    for far, near in pairwise(peaks(i / 40) for i in range(16, 67)):
        starts += unmatched(near, far)
        ends += unmatched(far, near)
    assert starts >= 3 and ends >= 3


def test_smooth_patches_interrupt_but_do_not_replace_the_ripples():
    # Sample 20 cm spans across the visible face. Smooth sand persists
    # over multiple rows and breaks up different parts of the slope.
    smooth = set()
    rippled = total = 0
    for row in range(6, 22):
        p = _ripple_profile(row / 10)
        for x_cm in range(-140, 141, 20):
            i = len(p) // 2 + 2 * x_cm
            relief = max(map(abs, p[i - 20 : i + 20]))
            if relief < 0.001:
                smooth.add((row, x_cm))
            rippled += relief > 0.003
            total += 1
    patches = {x for r, x in smooth if (r - 1, x) in smooth and (r + 1, x) in smooth}
    assert patches and min(patches) < 0 < max(patches)
    assert rippled > 0.75 * total


def _shadows(y, z):
    # Scan towards -X, carrying the horizon of the terrain along a grazing
    # ray. A normal map on a smooth slope cannot pass this check.
    horizon = float("-inf")
    shadow = []
    for i in range(1500, -1501, -1):
        x = i / 1000
        elevation = dunes.height(x, -1 + y * x) - z * x
        shadow.append(elevation < horizon - 0.0001)
        horizon = max(horizon, elevation)
    widths_mm = [len(list(run)) for dark, run in groupby(shadow) if dark]
    return widths_mm, shadow


def test_render_sun_profile():
    from leonardo.studio.dune_film import SUN

    x, y, z = SUN
    widths, shadow = _shadows(y / x, z / x)
    assert len(widths) == 8
    assert 0.044 < sum(shadow) / len(shadow) < 0.046


def test_low_sun_casts_separate_narrow_shadows():
    # Additional lower-angle stress test, separate from the render.
    widths_mm, shadow = _shadows(-0.15, 0.40)
    assert 19 <= len(widths_mm) <= 30
    assert 0.12 < sum(shadow) / len(shadow) < 0.36
    assert max(widths_mm) < 75


@pytest.fixture(scope="module")
def terrain():
    return dunes._terrain()


def test_connected_upward_mesh_matches_height_and_covers_the_foreground(terrain):
    vertices, faces = terrain
    assert (len(vertices), len(faces)) == (121_180, 240_500)
    assert len(faces) < 300_000
    boundary = set()
    for a, b, c in faces:
        ax, ay, _ = vertices[a]
        bx, by, _ = vertices[b]
        cx, cy, _ = vertices[c]
        assert (bx - ax) * (cy - ay) > (by - ay) * (cx - ax)
        for i, j in ((a, b), (b, c), (c, a)):
            if (j, i) in boundary:
                boundary.remove((j, i))
            else:
                assert (i, j) not in boundary
                boundary.add((i, j))
    # Euler characteristic of a single triangulated disk. No seam at the lip.
    assert 2 * len(vertices) - len(faces) - len(boundary) == 2
    for i, _ in boundary:
        x, y, z = vertices[i]
        if y <= dunes.ridge(x)[0]:
            u, v = _project(x, y, z)
            assert abs(u) > 0.5 or v < -0.5
    for x, y, z in vertices[::31]:
        assert abs(z - dunes.height(x, y)) < 1e-10


def test_gust_contact_and_ripple_relief_survive_triangulation(terrain):
    vertices, faces = terrain
    crest = [p for p in vertices if p[1] == dunes.ridge(p[0])[0]]
    for a, b in pairwise(crest):
        x, y, z = ((u + v) / 2 for u, v in zip(a, b))
        cy, cz = dunes.ridge(x)
        assert hypot(y - cy, z - cz) < 0.00001

    # Sample interiors, where a grid too coarse for the waves would flatten them.
    for i, j, k in faces[::37]:
        x, y, z = (sum(axis) / 3 for axis in zip(vertices[i], vertices[j], vertices[k]))
        if abs(x) < 0.43 * (7 + y):
            assert abs(z - dunes.height(x, y)) < 0.0003


def test_mesh_silhouette_is_only_the_shared_crest(terrain):
    vertices, _ = terrain
    lip = [_project(x, y, z) for x, y, z in vertices if y == dunes.ridge(x)[0]]
    assert len(lip) > 600
    assert lip[0][0] < -0.5 and lip[-1][0] > 0.5
    assert all(a < b and h < k for (a, h), (b, k) in pairwise(lip))
    for point in vertices:
        u, v = _project(*point)
        if abs(u) <= 0.5:
            i = bisect_right(lip, (u, float("inf")))
            (a, h), (b, k) = lip[i - 1], lip[i]
            assert v <= h + (k - h) * (u - a) / (b - a) + 1e-9


def test_standalone_worker_links_only_the_shaded_mesh(monkeypatch, terrain):
    monkeypatch.syspath_prepend(str(Path(dunes.__file__).parent))
    with patch.dict(sys.modules):
        sys.modules.pop("dunes", None)
        worker = import_module("dunes")
    assert worker.ridge(0.8) == dunes.ridge(0.8)
    monkeypatch.setattr(worker, "_terrain", lambda: terrain)
    bpy = Mock()
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    mat = bpy.data.materials.new.return_value
    tree = mat.node_tree
    nodes = Mock()
    tree.nodes = nodes
    shader = SimpleNamespace(inputs=defaultdict(Mock))
    nodes.__getitem__ = Mock(return_value=shader)
    created = defaultdict(list)

    def node(kind):
        item = SimpleNamespace(inputs=defaultdict(Mock), outputs=defaultdict(Mock))
        created[kind].append(item)
        if kind == "ShaderNodeValToRGB":
            item.color_ramp = SimpleNamespace(elements=[Mock(), Mock()])
        return item

    nodes.new.side_effect = node
    scene = Mock()
    obj = worker.build(scene)
    mesh = bpy.data.meshes.new.return_value
    mesh.from_pydata.assert_called_once_with(terrain[0], [], terrain[1], shade_flat=False)
    mesh.set_sharp_from_angle.assert_called_once()
    bpy.data.materials.new.assert_called_once_with("Sand.GarnetCopper")
    mesh.materials.append.assert_called_once_with(mat)
    bpy.data.objects.new.assert_called_once_with("Hero.Dune", mesh)
    scene.collection.objects.link.assert_called_once_with(obj)
    assert obj is bpy.data.objects.new.return_value
    assert mat.use_nodes and shader.inputs["Roughness"].default_value > 0.7
    targets = [call.args[1] for call in tree.links.new.call_args_list]
    assert shader.inputs["Base Color"] in targets
    assert shader.inputs["Normal"] in targets

    # Trace the three spatial scales through to the shader. The finest
    # grains should drive the bump even in geometrically smooth patches.
    sources = {dst: src for src, dst in (call.args for call in tree.links.new.call_args_list)}
    (coords,) = created["ShaderNodeTexCoord"]
    textures = created["ShaderNodeTexNoise"]
    scales = sorted(tex.inputs["Scale"].default_value for tex in textures)
    assert len(scales) == 3 and scales[0] < 5 and 20 < scales[1] < 80 and scales[2] > 300
    for tex in textures:
        assert sources[tex.inputs["Vector"]] is coords.outputs["Object"]
    (bump,) = created["ShaderNodeBump"]
    finest = max(textures, key=lambda tex: tex.inputs["Scale"].default_value)
    assert sources[bump.inputs["Height"]] is finest.outputs["Fac"]
    assert sources[shader.inputs["Normal"]] is bump.outputs["Normal"]

    (ramp,) = created["ShaderNodeValToRGB"]
    assert sources[shader.inputs["Base Color"]] is ramp.outputs["Color"]
    colours = {sources[ramp.inputs["Fac"]]}
    for mix in reversed(created["ShaderNodeMixRGB"]):
        assert 0 < mix.inputs[0].default_value < 1
        colours.remove(mix.outputs["Color"])
        colours.update(sources[mix.inputs[i]] for i in (1, 2))
    assert colours == {tex.outputs["Fac"] for tex in textures}
