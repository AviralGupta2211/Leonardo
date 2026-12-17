"""Cycles rendering and static-scene film-gate capture inside Blender."""

import json
import math
import sys
from pathlib import Path


def projection_error(reference, plate, offset):
    """Maximum error at both endpoints and the center, in output pixels."""
    errors = []
    for axis, size in enumerate((640, 360)):
        large = size + 128
        # Blender projects from the lower left. PNG rows run downward.
        shift = offset[axis] if axis == 0 else -offset[axis]
        for x in (0, size / 2, size):
            slope = (2 * x / size - 1 + reference[axis][2]) / reference[axis][axis]
            observed = (slope * plate[axis][axis] - plate[axis][2] + 1) * large / 2
            error = abs(observed - (64 + x + shift))
            if not math.isfinite(error) or error >= 0.002:
                raise ValueError("Overscan disagrees with Blender projection")
            errors.append(error)
    return max(errors)


def optical(scene, bpy, folder, meta, *, bank=False):
    """Record one ray lattice at twice the density, with a 64 px guard band."""
    camera = scene.camera
    lens = camera.data
    if (
        lens.type != "PERSP"
        or lens.sensor_fit != "HORIZONTAL"
        or lens.dof.use_dof
        or scene.render.use_motion_blur
        or scene.use_nodes
        or scene.render.use_border
    ):
        raise ValueError("Ineligible camera or compositor")
    for collection in (
        bpy.data.objects,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.shape_keys,
        bpy.data.materials,
        bpy.data.worlds,
        bpy.data.meshes,
        bpy.data.curves,
    ):
        for block in collection:
            if block != lens and block.animation_data:
                raise ValueError("Time-dependent scene")
            tree = getattr(block, "node_tree", None)
            if tree and tree.animation_data:
                raise ValueError("Animated shader")
    ad = lens.animation_data
    if (
        not ad
        or not ad.action
        or ad.drivers
        or ad.nla_tracks
        or {f.data_path for f in ad.action.fcurves} != {"shift_x", "shift_y"}
    ):
        raise ValueError("Expected only shift curves")
    samples = []
    projections = []
    for f in range(1, 97):
        scene.frame_set(f)
        samples.append([lens.shift_x, lens.shift_y])
        projections.append(
            camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=640, y=360)
        )
    scene.frame_set(1)
    lens.animation_data_clear()
    centers = [(min(a) + max(a)) * 0.5 for a in zip(*samples, strict=True)]
    # Horizontal sensor fit uses image width to normalize both axes.
    positions = [[(x - centers[0]) * 640, (centers[1] - y) * 640] for x, y in samples]
    if any(not math.isfinite(v) or abs(v) > 58 for row in positions for v in row):
        raise ValueError("Insufficient overscan")
    original = lens.lens
    ratio = 640 / 768
    lens.lens = original * ratio
    lens.shift_x, lens.shift_y = [v * ratio for v in centers]
    r = scene.render
    r.resolution_x, r.resolution_y = 1536, 976
    bpy.context.view_layer.update()
    plate = camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=1536, y=976)
    meta["max_projection_error_px"] = max(
        projection_error(ref, plate, off) for ref, off in zip(projections, positions, strict=True)
    )
    meta.update(offsets=positions, nominal_lens=original, gate_lens=lens.lens)
    if not bank:
        r.filepath = str(folder / "capture.png")
        bpy.ops.render.render(write_still=True)
        return
    # The same entrance pupil and full-pixel Cycles filter for each fractional phase.
    span = [max(abs(row[i]) for row in positions) for i in range(2)]
    if min(span) > 1e-5 or max(span) < 1:
        raise ValueError("Expected one nonconstant shift axis")
    axis = int(span[1] > span[0])
    r.resolution_x, r.resolution_y = 768, 488
    error = meta["max_projection_error_px"]
    for phase in range(4):
        x, y = (phase / 4, 0) if axis == 0 else (0, phase / 4)
        lens.shift_x = centers[0] * ratio + x / 768
        lens.shift_y = centers[1] * ratio - y / 768
        bpy.context.view_layer.update()
        matrix = camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=768, y=488)
        for ref, (dx, dy) in zip(projections, positions, strict=True):
            error = max(error, projection_error(ref, matrix, (dx - x, dy - y)))
        r.filepath = str(folder / f"phase_{phase}.png")
        bpy.ops.render.render(write_still=True)
    meta.update(axis=axis, max_projection_error_px=error, phase_count=4)


def render(job):
    import bpy

    folder = Path(job["dest"])
    if not folder.is_absolute() or Path(bpy.data.filepath).resolve() != folder / "shot.blend":
        raise ValueError("Unexpected project")
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type == "METAL"
    name = ", ".join(d.name for d in prefs.devices if d.use)
    if not name:
        raise RuntimeError("Metal unavailable")
    scene.cycles.device = "GPU"
    scene.render.use_persistent_data = True
    meta = {
        "adapter": name,
        "samples": scene.cycles.samples,
        "blender": bpy.app.version_string,
    }
    if job["mode"] in ("gate", "bank"):
        optical(scene, bpy, folder, meta, bank=job["mode"] == "bank")
    elif job["mode"] == "preview":
        scene.render.resolution_percentage = 50
        scene.cycles.samples = 3
        for f in (1, 48, 96):
            scene.frame_set(f)
            scene.render.filepath = str(folder / f"probe_{f}.png")
            bpy.ops.render.render(write_still=True)
    elif job["mode"] == "direct":
        scene.render.filepath = str(folder / "frame_")
        bpy.ops.render.render(animation=True)
    else:
        raise ValueError("Unknown mode")
    with (folder / (job["mode"] + ".json")).open("x") as f:
        json.dump(meta, f, allow_nan=False)


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text()))
