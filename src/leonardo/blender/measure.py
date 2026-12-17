"""Observe the open robot scene with Blender's --python measure.py -- /absolute/new.json."""

import json
import math
import sys
from pathlib import Path

FEET = ("foot_L", "foot_R")
EPSILON = 1e-6  # World units, for coplanarity and containment only.


def _world_vertices(obj):
    """Read modifier results directly from the evaluated object's mesh."""
    import numpy as np

    mesh = obj.data
    if not mesh.polygons or not mesh.vertices:
        raise ValueError(f"Empty mesh: {obj.name}")
    areas = np.empty(len(mesh.polygons), dtype=np.float32)
    mesh.polygons.foreach_get("area", areas)
    if not np.isfinite(areas).all() or areas.min() <= 0:
        raise ValueError(f"Invalid faces: {obj.name}")
    coords = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", coords.ravel())
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    if not np.bincount(indices, minlength=len(coords)).all():
        raise ValueError(f"Loose vertices: {obj.name}")

    matrix = np.asarray(obj.matrix_world, dtype=np.float64)
    world = coords @ matrix[:3, :3].T + matrix[:3, 3]
    if not np.isfinite(world).all() or np.linalg.det(matrix[:3, :3]) == 0:
        raise ValueError(f"Invalid transform or coordinates: {obj.name}")
    return world


def _contact(dais, polygons, feet):
    """Use the actual convex top cap of the beveled Dais, in either winding."""
    top = max(p[2] for p in dais)
    cap = {i for i, p in enumerate(dais) if top - p[2] <= EPSILON}
    face = next((p for p in polygons if p.loop_total == len(cap) and set(p.vertices) == cap), None)
    if face is None or len(cap) < 3 or len(cap) == len(dais):
        raise ValueError("Dais must have a single flat top face")
    outline = [dais[i][:2] for i in face.vertices]
    edges = list(zip(outline, outline[1:] + outline[:1]))
    area = sum(x * v - y * u for (x, y), (u, v) in edges)
    if abs(area) <= EPSILON**2:
        raise ValueError("Degenerate Dais top")

    gaps = {}
    soles = []
    for name in FEET:
        points = feet[name]
        bottom = min(p[2] for p in points)
        sole = [p[:2] for p in points if p[2] - bottom <= EPSILON]
        if len(sole) < 3 or len(sole) == len(points):
            raise ValueError(f"Missing flat sole: {name}")
        soles.extend(sole)
        gaps[name] = bottom - top

    # Each edge defines an inward half-plane. Test the entire sole, even at the lip.
    supported = True
    for (x, y), (u, v) in edges:
        dx, dy = u - x, v - y
        length = math.hypot(dx, dy)
        if length <= EPSILON:
            raise ValueError("Degenerate Dais edge")
        scale = math.copysign(1 / length, area)
        nx, ny = -dy * scale, dx * scale
        if any(nx * (a - x) + ny * (b - y) < -EPSILON for a, b in outline):
            raise ValueError("Non-convex Dais top")
        if any(nx * (a - x) + ny * (b - y) < -EPSILON for a, b in soles):
            supported = False
    return gaps, supported


def _bbox(camera, graph, render, meshes):
    import numpy as np

    projection = camera.calc_matrix_camera(
        graph,
        x=render.resolution_x,
        y=render.resolution_y,
        scale_x=render.pixel_aspect_x,
        scale_y=render.pixel_aspect_y,
    )
    view = camera.matrix_world.normalized().inverted()
    transform = np.asarray(projection @ view, dtype=np.float64)
    points = np.concatenate(meshes)
    clip = points @ transform[:, :3].T + transform[:, 3]
    # Perspective clip w is positive camera-space depth. Leave x and y unclamped.
    depth = clip[:, 3]
    near, far = camera.data.clip_start, camera.data.clip_end
    if not math.isfinite(far) or not 0 < near < far:
        raise ValueError("Invalid camera clipping range")
    if not np.isfinite(clip).all() or not near <= depth.min() <= depth.max() <= far:
        raise ValueError("Invalid or clipped robot depth")
    uv = 0.5 * (clip[:, :2] / depth[:, None] + 1)
    low, high = uv.min(axis=0), uv.max(axis=0)
    if not np.isfinite(uv).all() or not (high > low).all():
        raise ValueError("Degenerate robot projection")
    return low.tolist() + high.tolist()


def measure(bpy):
    scene = bpy.context.scene
    frames = []
    lens = None
    active = scene.camera
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        if active is None or active.type != "CAMERA" or scene.camera != active:
            raise ValueError("Missing or changing active camera")
        camera = active.evaluated_get(graph)
        current = camera.data.lens
        if camera.data.type != "PERSP" or not math.isfinite(current) or current <= 0:
            raise ValueError("Expected a perspective camera with positive focal length")
        if lens is not None and current != lens:
            raise ValueError("Focal length changes across frames")
        lens = current

        visible = {}
        for obj in scene.objects:
            if obj.type != "MESH" or obj.name == "Stage" or obj.name.startswith("Inlay_"):
                continue
            evaluated = obj.evaluated_get(graph)
            if evaluated.hide_render or not evaluated.visible_camera or not obj.visible_get():
                continue
            visible[obj.name] = evaluated
        missing = {"Dais", *FEET} - visible.keys()
        if missing:
            raise ValueError(f"Missing visible meshes: {sorted(missing)}")

        dais = visible.pop("Dais")
        meshes = {name: _world_vertices(obj) for name, obj in visible.items()}
        gaps, supported = _contact(
            _world_vertices(dais).tolist(),
            dais.data.polygons,
            {name: meshes[name].tolist() for name in FEET},
        )
        bbox = _bbox(camera, graph, scene.render, list(meshes.values()))
        frames.append({"frame": frame, "gaps": gaps, "bbox": bbox, "supported": supported})
    if not frames:
        raise ValueError("Empty timeline")
    return {"frames": frames, "lens_mm": lens, "version": bpy.app.version_string}


def main():
    import bpy

    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1 or not Path(args[0]).is_absolute():
        raise ValueError("Expected -- /absolute/new.json")
    payload = json.dumps(measure(bpy), allow_nan=False)
    with Path(args[0]).open("x", encoding="utf-8") as output:
        output.write(payload)


if __name__ == "__main__":
    main()
