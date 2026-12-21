"""Synthetic perspective and scene safety checks without Blender."""

import math
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from experiments.lumen_bounds import _bounds, project

P = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, -1, -2), (0, 0, -1, 0))
TRI = [(-1, 0, -4), (1, 0, -2), (0, 1, -4)]
FULL = (0, 0, 128, 64)


def bounds(*meshes, pad=0):
    return _bounds([(P, vertices) for vertices in meshes], 0.1, 128, 64, pad)


def test_perspective_bottom_left_and_exclusive_edges():
    assert bounds(TRI) == (48, 32, 96, 40)
    assert bounds(TRI, pad=3) == (45, 29, 99, 43)
    assert bounds([(-1, -1, -3), (1, 1, -3)]) == (42, 21, 86, 43)


def test_rotation_translation_and_tight_vertex_extrema():
    # A quarter turn about Z, then translate two units away from the camera.
    matrix = ((0, -1, 0, 0), (1, 0, 0, 0), (0, 0, -1, 0), (0, 0, -1, 2))
    triangle = [(1, 0, 0), (0, 1, -2), (0, -1, -2)]
    assert _bounds([(matrix, triangle)], 0.1, 128, 64, 0) == (48, 32, 80, 48)


def test_no_vertex_in_frame_but_edges_intersect():
    spanning = [(-5, -1, -2), (5, -1, -2), (0, 6, -2)]
    assert bounds(spanning, pad=2) == (0, 14, 128, 64)
    assert bounds([(-8, -8, -2), (8, -8, -2), (0, 8, -2)]) == FULL


def test_union_skips_only_wholly_outside_or_behind_meshes():
    outside = [(-4, -1, -2), (-3, 1, -2), (-5, 0, -2)]
    behind = [(1, 0, 1), (-1, 0, 1), (0, 1, 1)]
    assert bounds(TRI, outside, behind) == bounds(TRI)
    assert bounds(outside, behind) == FULL  # No usable border.
    assert bounds(TRI, [(0, -1, -2), (1, 0, -4)]) == (48, 16, 96, 40)
    # Padding can bring an otherwise offscreen silhouette back into frame.
    assert bounds(TRI, [(2.05, -1, -2), (3, 0, -2)], pad=3) == (45, 13, 128, 43)


@pytest.mark.parametrize("z", [2, 0, -0.01, -0.1, math.inf, math.nan])
def test_uncertain_depth_even_on_offscreen_mesh_invalidates_whole_crop(z):
    assert bounds(TRI, [(10, 10, -2), (11, 10, z), (12, 11, -1)]) == FULL


def test_invalid_inputs():
    assert bounds(TRI, [(math.nan, 0, -2)]) == FULL
    assert bounds(TRI, pad=-1) == FULL
    assert bounds() == FULL


@pytest.fixture
def view():
    # Only matrix composition is stubbed. Keep original and evaluated
    # objects separate to catch accidental use of unevaluated geometry.
    projection = MagicMock()
    clip = projection.__matmul__.return_value
    clip.__matmul__.return_value = P
    world = MagicMock()
    world.normalized.return_value.to_3x3.return_value.determinant.return_value = 1
    camera = NS(
        is_evaluated=True,
        type="CAMERA",
        data=NS(type="PERSP", dof=NS(use_dof=False), clip_start=0.1, clip_end=100),
        matrix_world=world,
        calc_matrix_camera=MagicMock(return_value=projection),
    )
    render = NS(
        engine="CYCLES",
        use_motion_blur=False,
        use_multiview=False,
        use_freestyle=False,
        pixel_aspect_x=1,
        pixel_aspect_y=2,
    )
    mesh = NS(
        is_evaluated=True,
        type="MESH",
        mode="OBJECT",
        is_instancer=False,
        instance_type="NONE",
        particle_systems=[],
        modifiers=[],
        material_slots=[],
        visible_camera=True,
        matrix_world=object(),
        data=NS(vertices=[NS(co=v) for v in TRI]),
    )
    source = NS(hide_render=False, evaluated_get=lambda graph: mesh, visible_get=lambda **kw: True)
    scene = NS(
        render=render,
        objects=[source],
        camera=NS(evaluated_get=lambda graph: camera),
        background_set=None,
        use_nodes=False,
        world=None,
    )
    graph = NS(
        scene=scene, mode="VIEWPORT", object_instances=[], view_layer=NS(material_override=None)
    )
    return scene, graph, camera, mesh


def test_evaluated_mesh_and_camera(view):
    scene, graph, camera, _ = view
    assert project(scene, graph, 128, 64) == (36, 20, 108, 52)
    camera.calc_matrix_camera.assert_called_once_with(graph, x=128, y=64, scale_x=1, scale_y=2)


@pytest.mark.parametrize(
    "change",
    [
        lambda s, g, c, m: setattr(s.render, "use_motion_blur", True),
        lambda s, g, c, m: setattr(c.data.dof, "use_dof", True),
        lambda s, g, c, m: setattr(c.data, "type", "PANO"),
        lambda s, g, c, m: g.object_instances.append(NS(is_instance=True)),
        lambda s, g, c, m: setattr(m, "instance_type", "COLLECTION"),
        lambda s, g, c, m: m.particle_systems.append(object()),
        lambda s, g, c, m: setattr(m, "is_evaluated", False),
    ],
)
def test_reject_unsupported_scene(view, change):
    scene, graph, *_ = view
    change(*view)
    assert project(scene, graph, 128, 64) == FULL


@pytest.mark.parametrize(
    "mode, kind, preview, render, supported",
    [
        ("VIEWPORT", "BEVEL", True, True, True),
        ("VIEWPORT", "BEVEL", False, True, False),
        ("VIEWPORT", "BEVEL", True, False, False),
        ("VIEWPORT", "SUBSURF", True, True, False),
        ("RENDER", "SUBSURF", False, True, True),
        ("RENDER", "NODES", True, True, False),
        ("RENDER", "FLUID", True, True, False),
    ],
)
def test_modifier_evaluation(view, mode, kind, preview, render, supported):
    scene, graph, _, mesh = view
    graph.mode = mode
    mesh.modifiers.append(NS(type=kind, show_viewport=preview, show_render=render))
    assert project(scene, graph, 128, 64) == ((36, 20, 108, 52) if supported else FULL)


@pytest.mark.parametrize("kind", ["LIGHT", "CURVE", "VOLUME", "POINTCLOUD"])
def test_unknown_contribution_overrides_valid_mesh(view, kind):
    scene, graph, _, mesh = view
    extra = NS(**vars(mesh))
    extra.type = kind
    scene.objects.append(NS(hide_render=False, evaluated_get=lambda graph: extra))
    assert project(scene, graph, 128, 64) == FULL
    if kind == "LIGHT":
        extra.visible_camera = False
        assert project(scene, graph, 128, 64) == (36, 20, 108, 52)


def test_world_volume(view):
    scene, graph, *_ = view
    volume = NS(is_linked=True)
    node = NS(type="OUTPUT_WORLD", inputs={"Volume": volume})
    scene.world = NS(use_nodes=True, node_tree=NS(nodes=[node]))
    assert project(scene, graph, 128, 64) == FULL
    volume.is_linked = False
    assert project(scene, graph, 128, 64) == (36, 20, 108, 52)
