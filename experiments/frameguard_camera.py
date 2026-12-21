"""Dolly the opened Forge hero camera. Pass -- PLAN.json NEW.blend RECEIPT.json.

Use Blender 4.5 -b --factory-startup --disable-autoexec SOURCE.blend
--python-exit-code 1 -P experiments/frameguard_camera.py before the separator.
Only integer frames 1..96 are constrained. Witness indices are zero-based.
"""

import hashlib
import math
import os
import struct
import sys
import tempfile
from array import array
from pathlib import Path

if __package__:
    from . import forge_audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import forge_audit

gear = forge_audit.gear
require = gear.require
FRAMES = range(1, 97)
RESOLUTION = (1920, 1080)
MARGIN = 0.035
PAD = 0.0001


def support(points, clip, projection, near, far):
    """Return the tightest lower bound, its witness and the far-plane upper bound.

    The camera moves along local +Z. Clip depth w becomes w+d and the
    numerator u becomes u-P[0,2]*d. Thus for either sign s and L=1-2m,
    s*(u-P[0,2]*d) <= L*(w+d) iff d >= (s*u-L*w)/(L+s*P[0,2]).
    Likewise for v. The optical axis must lie inside the inset rectangle.
    """
    limit = 1 - 2 * MARGIN
    sx, sy = projection[0][2], projection[1][2]
    require(
        tuple(projection[3]) == (0, 0, -1, 0) and max(abs(sx), abs(sy)) < limit,
        "unsupported perspective",
    )
    require(0 < near < far and all(math.isfinite(v) for row in clip for v in row), "clip")
    left, right = limit - sx, limit + sx
    bottom, top = limit - sy, limit + sy
    a, b, c, d = clip[0]
    e, f, g, h = clip[1]
    i, j, k, l = clip[3]
    lower = deepest = -math.inf
    witness = None
    for index, (x, y, z) in enumerate(points):
        u = a * x + b * y + c * z + d
        v = e * x + f * y + g * z + h
        w = i * x + j * y + k * z + l
        deepest = max(deepest, w)
        # Remove the shift to get numerators invariant under the dolly.
        # Only the side in each numerator's direction can constrain depth.
        horizontal, vertical = u + sx * w, v + sy * w
        dx = horizontal / right if horizontal >= 0 else -horizontal / left
        dy = vertical / top if vertical >= 0 else -vertical / bottom
        depth = max(dx, dy, near)
        bound = depth - w
        if bound > lower:
            lower = bound
            if depth == dx:
                axis, side = "x", "right" if horizontal >= 0 else "left"
            elif depth == dy:
                axis, side = "y", "top" if vertical >= 0 else "bottom"
            else:
                axis, side = "z", "near"
            witness = {
                "vertex": index,
                "axis": axis,
                "side": side,
                "clip_xyw": [u, v, w],
                "shift": [sx, sy],
            }
    require(witness is not None and math.isfinite(lower), "empty or invalid support")
    return lower, witness, far - deepest


def local_vertices(obj):
    # Forge wheels are rigid. tagged_wheels excludes shape keys and deforming
    # modifiers. Copy the evaluated coordinates before the next graph update.
    vertices = obj.data.vertices
    buf = array("f", [0]) * (3 * len(vertices))
    vertices.foreach_get("co", buf)
    require(buf and all(map(math.isfinite, buf)), "wheel vertices")
    return list(struct.iter_unpack("fff", buf))


def solve(context, camera, wheels):
    scene = context.scene
    render = scene.render
    points, poses = {}, []
    lower, upper = -math.inf, math.inf
    for frame in FRAMES:
        scene.frame_set(frame)
        graph = context.evaluated_depsgraph_get()
        require(scene.camera == camera and scene.frame_current_final == frame, "camera or time")
        cam = camera.evaluated_get(graph)
        data = cam.data
        require(data.type == "PERSP" and data.lens == 59 and data.sensor_width == 36, "lens")
        projection = cam.calc_matrix_camera(
            graph,
            x=RESOLUTION[0],
            y=RESOLUTION[1],
            scale_x=render.pixel_aspect_x,
            scale_y=render.pixel_aspect_y,
        )
        pose = cam.matrix_world.normalized()
        poses.append(pose)
        view_projection = projection @ pose.inverted()
        for name, obj in wheels.items():
            wheel = obj.evaluated_get(graph)
            if frame == 1:
                points[name] = local_vertices(wheel)
            bound, hit, ceiling = support(
                points[name],
                view_projection @ wheel.matrix_world,
                projection,
                data.clip_start,
                data.clip_end,
            )
            upper = min(upper, ceiling)
            if bound > lower:
                lower = bound
                witness = dict(hit, frame=frame, object=obj.name, wheel=name, required_dolly=bound)
    minimum = max(0.0, lower)
    applied = minimum + PAD
    require(applied <= upper, "dolly exceeds far clip")
    return poses, {
        "camera": camera.name,
        "resolution": list(RESOLUTION),
        "frames_checked": len(poses),
        "vertices_per_frame": {name: len(p) for name, p in points.items()},
        "margin": MARGIN,
        "lower_bound": minimum,
        "roundoff": PAD,
        "applied_dolly": applied,
        "witness": witness,
    }


def dolly(context, camera, poses, distance):
    """Keep the existing action, key times, interpolation and rotation channels."""
    curves = [c for c in camera.animation_data.action.fcurves if c.data_path == "location"]
    require(len(curves) == 3 and {c.array_index for c in curves} == {0, 1, 2}, "location curves")
    for curve in curves:
        axis = curve.array_index
        require(len(curve.keyframe_points) == len(FRAMES), "location key count")
        for frame, point, pose in zip(FRAMES, curve.keyframe_points, poses, strict=True):
            require(
                point.co[0] == frame and abs(point.co[1] - pose[axis][3]) < 1e-6, "location key"
            )
            point.co[1] = pose[axis][3] + distance * pose[axis][2]
        curve.update()

    for frame, pose in zip(FRAMES, poses, strict=True):
        context.scene.frame_set(frame)
        cam = camera.evaluated_get(context.evaluated_depsgraph_get())
        actual = cam.matrix_world.normalized()
        for axis in range(3):
            expected = pose[axis][3] + distance * pose[axis][2]
            require(abs(actual[axis][3] - expected) < 1e-6, "evaluated dolly")
            require(tuple(actual[axis][:3]) == tuple(pose[axis][:3]), "camera rotation")


def run(bpy, source, destination, receipt, assembly=False):
    flags = sys.argv[: sys.argv.index("--")]
    require(
        bpy.app.background
        and bpy.app.version[:2] == (4, 5)
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and not bpy.app.autoexec_fail,
        "expected Blender 4.5 background with factory startup and autoexec disabled",
    )
    blend = Path(bpy.data.filepath)
    require(bpy.data.is_saved and blend.is_file() and blend.suffix == ".blend", "saved source")
    require(destination.suffix == ".blend" and receipt.suffix == ".json", "output extensions")
    if any(os.path.lexists(path) for path in (destination, receipt)):
        raise FileExistsError("expected fresh blend and receipt paths")
    source_hash = gear.digest(blend)
    payload = source.read_bytes()
    plan_hash = hashlib.sha256(payload).hexdigest()
    plan = forge_audit.read_plan(payload)
    scene = bpy.context.scene
    require(scene.get("leo_source_hash") == plan_hash, "source hash")
    require(scene.get("forge_preset") == "hero", "expected Forge hero")
    require((scene.frame_start, scene.frame_end, scene.frame_step) == (1, 96, 1), "timeline")
    r = scene.render
    require(
        (r.resolution_x, r.resolution_y) == RESOLUTION
        and r.resolution_percentage == 100
        and not r.use_border,
        "expected full HD",
    )
    camera = scene.camera
    require(
        camera and camera.name == "Track" and camera.parent is None and not camera.constraints,
        "expected unparented Track",
    )
    wheels = gear.tagged_wheels(scene, plan["wheels"])
    if assembly:
        parts = {ob.name: ob for ob in scene.objects if ob.type == "MESH"}
        require("Studio tabletop" in parts and "Lower case" in parts, "Expected Forge assembly")
        del parts["Studio tabletop"]
        require(set(wheels).issubset(parts), "Missing wheels")
        wheels = parts
    require(all(not obj.data.animation_data for obj in wheels.values()), "animated mesh")
    original = scene.frame_current, scene.frame_subframe
    try:
        poses, report = solve(bpy.context, camera, wheels)
        dolly(bpy.context, camera, poses, report["applied_dolly"])
    finally:
        scene.frame_set(original[0], subframe=original[1])

    # Publish a completed copy without risking an overwrite, even on a race.
    with tempfile.TemporaryDirectory(dir=destination.absolute().parent) as directory:
        temp = Path(directory) / "camera.blend"
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(temp), copy=True, relative_remap=False, compress=True
        )
        require("FINISHED" in result, "save failed")
        require(
            gear.digest(blend) == source_hash and gear.digest(source) == plan_hash, "input changed"
        )
        report.update(
            blender=list(bpy.app.version),
            plan_sha256=plan_hash,
            source_blend_sha256=source_hash,
            destination_blend_sha256=gear.digest(temp),
        )
        os.link(temp, destination)
    with receipt.open("xb") as stream:
        stream.write(gear.encode(report))
    return report


if __name__ == "__main__":
    import bpy

    plan_path, blend_path, receipt_path, *options = sys.argv[sys.argv.index("--") + 1 :]
    require(options in ([], ["--assembly"]), "Unexpected camera options")
    run(bpy, Path(plan_path), Path(blend_path), Path(receipt_path), bool(options))
