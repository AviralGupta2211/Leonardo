"""Sizing, projection and guards, using no Blender installation or renders."""

import math
import random
from itertools import pairwise, product
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from experiments import interval_plan as p
from experiments import interval_stage as stage


def _cost(boxes, penalty):
    dims = [p.dimensions(b) for b in boxes]
    return sum(map(p.area, boxes)) + penalty * (1 + sum(a != b for a, b in pairwise(dims)))


def _exhaustive(boxes, penalty):
    for cuts in product((False, True), repeat=len(boxes) - 1):
        total = 0
        start = 0
        for end, cut in enumerate((*cuts, True), 1):
            if cut:
                sizes = [p.dimensions(b) for b in boxes[start:end]]
                w = max(s[0] for s in sizes)
                h = max(s[1] for s in sizes)
                total += (end - start) * w * h + penalty
                start = end
        yield total


def test_interval_over_all_partitions_and_bounds():
    rng = random.Random(4)
    for n in range(1, 8):
        boxes = []
        for _ in range(n):
            x, u = sorted(rng.sample(range(18), 2))
            y, v = sorted(rng.sample(range(12), 2))
            boxes.append((x, y, u, v))
        for penalty in (0, 8, 60, 10000):
            got = p.plan("interval", (17, 11), boxes, penalty)
            assert _cost(got, penalty) == min(_exhaustive(boxes, penalty))
            for mode in p.MODES:
                for box, planned in zip(boxes, p.plan(mode, (17, 11), boxes, penalty), strict=True):
                    a, b, c, d = planned
                    x, y, u, v = box
                    assert 0 <= a <= x < u <= c <= 17 and 0 <= b <= y < v <= d <= 11


def test_controls_and_uncertain_pose():
    size = 100, 70
    full = (0, 0, *size)
    b = [(0, 1, 20, 20), (53, 50, 100, 70)]
    assert p.plan("fixed", size, b, 0) == [(0, 1, 100, 70)] * 2
    assert p.plan("track", size, b, 0) == b
    assert p.plan("slide", size, b, 0) == [(0, 0, 47, 20), b[1]]
    assert p.plan("interval", size, b, 1) == b
    assert p.plan("interval", size, b, 10000) == p.plan("slide", size, b, 0)
    assert all(p.plan(m, size, [*b, full], 12)[2] == full for m in p.MODES)


@pytest.mark.parametrize("boxes", [[], [(1, 2, 1, 3)], [(1, 0, 4, 8)], [(True, 2, 3, 4)]])
def test_bad_plan(boxes):
    with pytest.raises(ValueError):
        p.plan("interval", (4, 4), boxes, 0)


def test_projection_includes_disconnected_receiver_and_converts_y():
    projection = MagicMock()
    clip = projection.__matmul__.return_value
    clip.__matmul__.return_value = (
        (1, 0, 0, 0),
        (0, 1, 0, 0),
        (0, 0, -1, -2),
        (0, 0, -1, 0),
    )
    camera = NS(
        is_evaluated=True,
        matrix_world=MagicMock(),
        calc_matrix_camera=lambda *a, **kw: projection,
        data=NS(type="PERSP", clip_start=0.1, dof=NS(use_dof=False)),
    )
    r = NS(
        use_motion_blur=False,
        use_multiview=False,
        use_freestyle=False,
        film_transparent=False,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
    )
    scene = NS(
        render=r,
        background_set=None,
        use_nodes=False,
        sequence_editor=None,
        world=NS(use_nodes=False, color=stage.SKY),
        cycles=NS(pixel_filter_type="BOX"),
        camera=NS(evaluated_get=lambda _: camera),
        objects=[],
    )
    graph = NS(
        scene=scene,
        mode="VIEWPORT",
        view_layer=NS(material_override=None),
        object_instances=[],
    )

    def add(bounds):
        obj = NS(
            is_evaluated=True,
            hide_render=False,
            is_instancer=False,
            instance_type="NONE",
            particle_systems=[],
            type="MESH",
            mode="OBJECT",
            modifiers=[],
            material_slots=[],
            bound_box=bounds,
            matrix_world=object(),
        )
        scene.objects.append(
            NS(
                hide_render=False,
                visible_get=lambda **kw: True,
                evaluated_get=lambda _: obj,
            )
        )
        return obj

    add(list(product((-1, 0), (0, 1), (-4, -3))))
    right = add(list(product((1, 2), (0, 1), (-4, -3))))
    assert stage.support(scene, graph, (240, 120)) == (72, 32, 208, 68)
    right.bound_box.append((2, 0, 0))
    assert stage.support(scene, graph, (240, 120)) == (0, 0, 240, 120)
    with pytest.raises(ValueError, match="Unsupported"):
        camera.data.dof.use_dof = True
        stage.support(scene, graph, (240, 120))
    camera.data.dof.use_dof = False
    with pytest.raises(ValueError, match="Unsupported"):
        scene.world.use_nodes = True
        stage.support(scene, graph, (240, 120))


def test_border_and_full_reset():
    render = NS()
    stage.set_border(render, (500, 34, 580, 96), (640, 360))
    assert render.use_border and render.use_crop_to_border
    assert int(render.border_min_y * 360) == 264
    assert int(render.border_max_y * 360) == 326
    assert int(render.border_min_x * 640) == 500
    stage.set_border(render, (0, 0, 640, 360), (640, 360))
    assert not render.use_border and not render.use_crop_to_border


@pytest.mark.parametrize("width", [3.58, 4.62])
def test_physical_arc_and_clear_frame_around_receiver(width):
    # Independent perspective projection of the whole plinth and an
    # overestimate of the train. This is a fixture design test only.
    eyes = set()
    for frame in range(1, 97):
        eye, target, shift = stage.camera_pose(frame, width)
        eyes.add(eye)
        d = math.dist(eye, target)
        z = [(a - b) / d for a, b in zip(eye, target, strict=True)]
        az = math.atan2(z[0], -z[1])
        x = (math.cos(az), math.sin(az), 0)
        y = (-z[2] * x[1], z[2] * x[0], math.hypot(*z[:2]))
        for v in product((-width / 2, width / 2), (-1.275, 1.275), (-0.731, 0.361)):

            def dot(axis, v=v, eye=eye):
                return sum((a - b) * c for a, b, c in zip(v, eye, axis, strict=True))

            scale = 59 / (36 * -dot(z))
            assert abs(dot(x) * scale - shift) < 0.49
            assert abs(dot(y) * scale * 16 / 9) < 0.49
    assert len(eyes) == 96
