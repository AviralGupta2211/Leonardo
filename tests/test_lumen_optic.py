"""Opt-in mesh checks. Set BLENDER to the Blender 4.5 executable for pytest."""

import os
import subprocess
import sys
from pathlib import Path


def test_optic_in_blender():
    import pytest

    blender = os.environ.get("BLENDER")
    if not blender:
        pytest.skip("Set BLENDER to run the optic geometry checks")
    subprocess.run(
        [
            blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            __file__,
        ],
        check=True,
    )


def _check(variant):
    import bpy
    import numpy as np

    from experiments.lumen_optic import build

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    settings = scene.render

    def stage():
        return (
            scene.world,
            scene.camera,
            scene.frame_start,
            scene.frame_end,
            settings.engine,
            settings.resolution_x,
            settings.resolution_y,
            settings.film_transparent,
        )

    before = stage()
    root = build(scene, variant)
    assert stage() == before
    assert set(scene.objects) == {root, *root.children_recursive}
    assert {o.type for o in scene.objects} == {"MESH", "EMPTY"}
    assert not bpy.data.libraries and not bpy.data.curves
    focus = scene.objects["Prime | focus ring"]
    front = scene.objects["Prime | floating cell"]
    assert scene.frame_current == 1 and front.location.z == 0
    initial_angle = focus.rotation_euler.z
    local = {}
    for obj in scene.objects:
        if obj.type == "MESH":
            mesh = obj.data
            assert mesh.polygons and not mesh.validate(), obj.name
            xyz = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", xyz)
            local[obj] = xyz.reshape((-1, 3)).astype(float)

    bounds = []
    for frame in range(1, 97):
        scene.frame_set(frame)
        points = []
        for obj, vertices in local.items():
            transform = np.array(obj.matrix_world)
            points.append(vertices @ transform[:3, :3].T + transform[:3, 3])
        xyz = np.concatenate(points)
        radius = np.hypot(xyz[:, 0], xyz[:, 1]).max()
        low, high = xyz[:, 2].min(), xyz[:, 2].max()
        assert radius <= 1.1 and -1.18 <= low < high <= 1.18, (variant, frame)
        bounds.append((radius, low, high))

    assert np.all(np.diff([hi for _, _, hi in bounds]) > 0)
    assert initial_angle > 0 > focus.rotation_euler.z
    print(
        variant,
        len(local),
        "meshes",
        sum(len(o.data.loop_triangles) for o in local),
        "triangles",
        "max radius",
        max(row[0] for row in bounds),
        "Z range",
        min(row[1] for row in bounds),
        bounds[-1][2],
    )
    collar = next(o for o in local if o.name.endswith(" collar"))
    return len(local[collar]), collar.active_material.name


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    classic_count, classic_mat = _check("classic")
    assert _check("pilot") == (classic_count, classic_mat)
    brass_count, brass_mat = _check("brass")
    assert brass_count != classic_count and brass_mat != classic_mat
