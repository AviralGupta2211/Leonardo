"""Blender 4.5 worker. Reuse Forge and Alloy with bulk projection and mesh packing."""

import math
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import alloy_extract as alloy
    from . import forge_audit as audit
    from . import forge_stage as stage
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_extract as alloy
    import forge_audit as audit
    import forge_stage as stage

AUDITED = b"RAPIDBUILD_AUDITED"


class Projection:
    """Reuse the immutable points from tooth_section across verified snapshots."""

    def __init__(self):
        self.coordinates = {}

    def __call__(self, points, clip, camera):
        import numpy as np

        # Forge compares the entire evaluated wheel and shaft to frame 1 before
        # every projection. Retain the list too so its identity cannot be reused.
        key = id(points)
        if key not in self.coordinates:
            self.coordinates[key] = points, np.asarray(points, dtype=np.float64).T.copy()
        x, y, z = self.coordinates[key][1]

        def row(i):
            a, b, c, d = clip[i]
            return a * x + b * y + c * z + d

        depth = row(3)
        audit.require(
            np.isfinite(depth).all()
            and camera.clip_start <= depth.min()
            and depth.max() <= camera.clip_end,
            "wheel depth",
        )
        # Preserve the scalar operation order, including unclamped bounds.
        u = 0.5 + 0.5 * row(0) / depth
        v = 0.5 + 0.5 * row(1) / depth
        bounds = list(map(float, (u.min(), v.min(), u.max(), v.max())))
        audit.require(all(map(math.isfinite, bounds)), "wheel projection")
        return bounds


def pack_mesh(mesh, surfaces):
    """Alloy's little-endian padded records, indexed by vertex AND split corner."""
    import numpy as np

    def read(items, field, dtype, width=1):
        data = np.empty((len(items), width), dtype=dtype)
        items.foreach_get(field, data.ravel())
        return data

    def indices(field, width, size, label):
        ids = read(triangles, field, np.int32, width)
        alloy.require(ids.min() >= 0 and ids.max() < size, label)
        return ids

    mesh.calc_loop_triangles()
    triangles = mesh.loop_triangles
    count = len(triangles)
    alloy.require(count, "empty mesh")
    positions = read(mesh.vertices, "co", np.float32, 3)
    alloy.require(np.isfinite(positions).all(), "nonfinite vertex")
    normals = read(mesh.corner_normals, "vector", np.float32, 3).astype(np.float64)
    alloy.require(len(normals) == len(mesh.loops), "missing corner normals")
    # Keep the reference hypot rounding before binary64 division and float32 packing.
    lengths = np.fromiter(map(math.hypot, *normals.T), dtype=np.float64, count=len(normals))
    alloy.require(np.isfinite(lengths).all() and (lengths > 0).all(), "invalid corner normal")
    normals /= lengths[:, None]
    vertices = indices("vertices", 3, len(positions), "invalid vertex")
    loops = indices("loops", 3, len(normals), "invalid corner")
    slots = indices("material_index", 1, len(surfaces), "missing material slot")
    data = bytearray(count * alloy.TRIANGLE.size)
    records = np.frombuffer(data, dtype="<f4").reshape(count, 8, 4)
    records[:, :3, :3] = positions[vertices]
    records[:, 3:6, :3] = normals[loops]
    records.reshape(count, 32)[:, 24:30] = np.asarray(surfaces, dtype="<f4")[slots.ravel()]
    return data


def run(bpy, source, report, preset, dest=None):
    scene = bpy.context.scene
    render = scene.render
    audit.require(
        Path(bpy.data.filepath).resolve() == source.with_suffix(".blend")
        and scene.get("forge_preset") == preset
        and render.engine == "CYCLES"
        and (render.resolution_x, render.resolution_y, render.resolution_percentage)
        == (1920, 1080, 100)
        and render.fps == 24
        and render.fps_base == 1,
        "wrong reopened shot",
    )
    # Check preset identity on the conventional path too, without exporting meshes.
    plan = audit.read_plan(source.read_bytes())
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    sky = stage.light_balance(preset)[0]
    rig, bounds = audit.rig, audit.screen_bounds

    def checked_rig(*args):
        cam, key, projection = rig(*args)
        eye = stage.motion((scene.frame_current_final - 1) / (alloy.LAST - 1), width, preset)[0]
        audit.require(math.dist(cam.matrix_world.translation, eye) < 1e-5, "wrong camera preset")
        audit.require(math.dist(scene.world.color, sky) < 1e-5, "wrong fill")
        return cam, key, projection

    # Scope the two numerical replacements to this worker. All original frame,
    # modifier, topology, visibility, material and hash checks run unchanged.
    audit.rig, audit.screen_bounds = checked_rig, Projection()
    try:
        result = audit.run(bpy, source, report)
    finally:
        audit.rig, audit.screen_bounds = rig, bounds
    if not result["passed"]:
        raise audit.gear.Mismatch(result["failures"][0])
    print("\n" + AUDITED.decode(), flush=True)
    if dest is not None:
        start = perf_counter()
        original = alloy.pack_mesh
        alloy.pack_mesh = pack_mesh
        try:
            alloy.run(bpy, dest)
        finally:
            alloy.pack_mesh = original
        print("Alloy extraction seconds (overlaps host verification)", perf_counter() - start)


if __name__ == "__main__":
    import bpy

    src, output, preset, *export = sys.argv[sys.argv.index("--") + 1 :]
    run(bpy, Path(src), Path(output), preset, *map(Path, export))
