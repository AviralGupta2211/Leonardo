"""Read back Lumen transforms and mesh fingerprints in a fresh Blender process."""

import hashlib
import itertools
import json
import sys
from math import degrees
from pathlib import Path


def fingerprint(objects):
    import numpy as np

    digest = hashlib.sha256()
    triangles = 0
    for obj in objects:
        mesh = obj.data
        triangles += len(mesh.loop_triangles)
        for label, values, prop, stride, dtype in (
            ("co", mesh.vertices, "co", 3, np.float32),
            ("loops", mesh.loops, "vertex_index", 1, np.int32),
            ("faces", mesh.polygons, "loop_total", 1, np.int32),
            ("slots", mesh.polygons, "material_index", 1, np.int32),
        ):
            a = np.empty(len(values) * stride, dtype=dtype)
            values.foreach_get(prop, a)
            identity = [obj.name, label, len(a), [m.name for m in mesh.materials]]
            digest.update(json.dumps(identity).encode())
            digest.update(a.tobytes())
    return digest.hexdigest(), triangles


def inspect():
    import bpy

    scene = bpy.context.scene
    meshes = sorted([o for o in scene.objects if o.type == "MESH"], key=lambda x: x.name)
    if (scene.frame_start, scene.frame_end, scene.render.fps) != (1, 96, 24) or bpy.data.libraries:
        raise ValueError("Unexpected dependencies or timeline")
    shape, n = fingerprint(meshes)
    (collar,) = [o for o in meshes if o.name.endswith(" collar")]
    focus = scene.objects["Prime | focus ring"]
    front = scene.objects["Prime | floating cell"]
    sweep = scene.objects["Travelling silk"]
    positions = []
    motion = hashlib.sha256()
    for f in range(1, 97):
        scene.frame_set(f)
        row = [
            degrees(focus.rotation_euler.z),
            front.location.z,
            *scene.camera.location,
            *sweep.location,
            sweep.data.energy,
        ]
        positions.append(row)
        matrices = [[list(v) for v in obj.matrix_world] for obj in [scene.camera, sweep, *meshes]]
        motion.update(json.dumps([row, matrices], allow_nan=False).encode())
    if not all(
        a[0] > b[0] and a[1] < b[1] and a[2:5] != b[2:5] and a[5:8] != b[5:8]
        for a, b in itertools.pairwise(positions)
    ):
        raise ValueError("Stalled motion")
    with Path(bpy.data.filepath).open("rb") as stream:
        project = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "project": project,
        "mesh_sha256": shape,
        "motion_sha256": motion.hexdigest(),
        "frames": len(positions),
        "meshes": len(meshes),
        "triangles": n,
        "collar_vertices": len(collar.data.vertices),
        "collar_finish": collar.active_material.name,
        "open": positions[0],
        "close": positions[-1],
    }


if __name__ == "__main__":
    data = inspect()
    with Path(sys.argv[sys.argv.index("--") + 1]).open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
