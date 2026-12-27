"""Stage three editable camera tracks on the unchanged Forge mechanism. Blender 4.5."""
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

repo, out = (Path(p).resolve() for p in sys.argv[sys.argv.index("--") + 1 :])
sys.path.insert(0, str(repo / "experiments"))
import frameguard_camera as guard

scene = bpy.context.scene
source = Path(bpy.data.filepath)
record = json.loads(source.with_name("original-report.json").read_bytes())
identity = hashlib.sha256(source.read_bytes()).hexdigest()
assert record["passed"] and identity == record["blend_sha256"]
assert record["frames_checked"] == 96 and scene.render.fps == 24
plan = json.loads(scene["leo_source"])
wheels = guard.gear.tagged_wheels(scene, plan["wheels"])
assembly = {o.name: o for o in scene.objects if o.type == "MESH" and o.name != "Studio tabletop"}
assert len(assembly) == 23 and len(wheels) == 3
out.mkdir(parents=True, exist_ok=False)
track = scene.camera
framing = {}


def guarded(name, subjects):
    cam = track.copy()
    cam.data = track.data.copy()
    cam.animation_data.action = track.animation_data.action.copy()
    cam.name = name
    cam.data.name = name + " · 59 mm"
    scene.collection.objects.link(cam)
    scene.camera = cam
    poses, proof = guard.solve(bpy.context, cam, subjects)
    guard.dolly(bpy.context, cam, poses, proof["applied_dolly"])
    framing[name] = proof
    return cam


wide = guarded("Survey", assembly)
hero = guarded("Drive", wheels)


def compose(cam, visible, wide_shot, desired_border):
    """Use one focal length and one sensor shift for the whole take. Verify projected vertices after solving."""
    import numpy as np
    scene.camera = cam
    mesh = {}

    def boxes():
        low = np.full((2, 2), np.inf)
        high = -low
        for frame in range(1, 97):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            eye = cam.evaluated_get(graph)
            clip = eye.calc_matrix_camera(graph, x=1920, y=1080) @ eye.matrix_world.inverted()
            for name, ob in assembly.items():
                protect = wide_shot or name in wheels
                if not protect and frame not in visible:
                    continue
                placed = ob.evaluated_get(graph)
                if name not in mesh:
                    vertices = placed.data.vertices
                    points = np.empty(len(vertices) * 3, np.float32)
                    vertices.foreach_get("co", points)
                    mesh[name] = points.reshape(-1, 3).T.astype(np.float64)
                matrix = np.array(clip @ placed.matrix_world)
                q = np.einsum("ij,jk->ik", matrix[[0, 1, 3], :3], mesh[name]) + matrix[[0, 1, 3], 3, None]
                assert (q[2] > 0).all()
                xy = q[:2] / q[2]
                lo, hi = xy.min(axis=1), xy.max(axis=1)
                for i, enabled in enumerate((protect, frame in visible)):
                    if enabled:
                        low[i] = np.minimum(low[i], lo)
                        high[i] = np.maximum(high[i], hi)
        return low, high

    lo, hi = boxes()
    limits = 1 - 2 * np.array([0.035, desired_border])[:, None]
    # Intersect ranges of translations allowed by both sets of vertices.
    def allowed(scale):
        return (-limits - scale * lo).max(axis=0), (limits - scale * hi).min(axis=0)
    lower, upper = 0.0, 1.22
    for _ in range(36):
        k = (upper + lower) / 2
        min_d, max_d = allowed(k)
        if (min_d <= max_d).all():
            lower = k
        else:
            upper = k
    scale = lower * 0.998
    assert 0.78 < scale < 1.22
    shift = np.clip(-scale * (lo[1] + hi[1]) / 2, *allowed(scale))
    cam.data.lens *= scale
    cam.data.shift_x = -float(shift[0]) / 2
    cam.data.shift_y = -float(shift[1]) * 1080 / 3840
    cam.data.name = f"{cam.name} · {cam.data.lens:.1f} mm"
    low, high = boxes()
    actual = (1 - np.maximum(np.abs(low), np.abs(high))) / 2
    assert actual[0].min() >= 0.035 and actual[1].min() >= desired_border, actual
    framing[cam.name]["composition"] = {
        "visible": [visible.start, visible.stop - 1], "lens": cam.data.lens,
        "shift": [cam.data.shift_x, cam.data.shift_y], "old_bounds_ndc": [lo[1].tolist(), hi[1].tolist()],
        "visible_bounds_ndc": [low[1].tolist(), high[1].tolist()],
        "global_subject_margins": actual[0].tolist(), "visible_assembly_margins": actual[1].tolist()
    }
    print(cam.name, framing[cam.name]["composition"], flush=True)


compose(wide, range(1, 40), True, 0.095)
compose(hero, range(73, 97), False, 0.038)
lens = bpy.data.cameras.new("Contact · 85 mm")
lens.lens = 85
lens.sensor_width = 36
lens.dof.use_dof = True
lens.dof.aperture_fstop = 3.5
lens.dof.aperture_blades = 9
macro = bpy.data.objects.new("Contact", lens)
scene.collection.objects.link(macro)
# Glance across the idler and follow a flank towards the output bearing.
for frame in range(1, 97):
    v = min(1.0, max(0.0, (frame - 31) / 49.0))
    u = v * v * (3 - 2 * v)
    yaw, angle, distance = -0.53 + 0.34 * u, math.radians(34 + 11 * u), 3.46 - 0.22 * u
    target = Vector((-0.105 + 0.635 * u, -0.016, 0.132))
    radial = distance * math.cos(angle)
    macro.location = target + Vector((radial * math.sin(yaw), -radial * math.cos(yaw), distance * math.sin(angle)))
    macro.rotation_euler = (target - macro.location).to_track_quat("-Z", "Y").to_euler()
    lens.dof.focus_distance = (macro.location - Vector((0.16, 0, 0.138))).length
    lens.dof.keyframe_insert("focus_distance", frame=frame)
    for key in ("location", "rotation_euler"):
        macro.keyframe_insert(key, frame=frame)
scene.camera = wide
for start, cam in ((1, wide), (40, macro), (73, hero)):
    marker = scene.timeline_markers.new(cam.name, frame=start)
    marker.camera = cam
render, cycles = scene.render, scene.cycles
render.use_motion_blur = True
render.motion_blur_shutter = 0.19
render.use_persistent_data = True
render.resolution_percentage = 100
render.image_settings.file_format = "PNG"
render.image_settings.compression = 20
render.image_settings.color_depth = "8"
render.image_settings.color_mode = "RGB"
render.filepath = "//render/frame-"
cycles.seed = 37
cycles.use_animated_seed = False
cycles.pixel_filter_type = "BLACKMAN_HARRIS"
cycles.filter_width = 1.4
cycles.samples = 96
cycles.adaptive_threshold = 0.012
cycles.use_adaptive_sampling = True
cycles.use_denoising = True
cycles.denoiser = "OPENIMAGEDENOISE"
scene.frame_set(1)
for frame in range(1, 97):
    scene.frame_set(frame)
    assert scene.camera == (wide if frame < 40 else macro if frame < 73 else hero)
    for wheel in plan["wheels"]:
        angle = wheel["phase"] + (frame - 1) * wheel["omega"] / 95
        assert abs(wheels[wheel["id"]].rotation_euler.z - angle) < 1e-5
scene.frame_set(1)
project = out / "Forge-Studio.blend"
assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(project), compress=True)
assert identity == hashlib.sha256(source.read_bytes()).hexdigest()
proof = {"source_sha256": identity, "project_sha256": hashlib.sha256(project.read_bytes()).hexdigest(),
         "framing": framing, "rotation_checked": 96, "cuts": [40, 73], "cameras": [wide.name, macro.name, hero.name],
         "fps": 24, "size": [1920, 1080], "samples": cycles.samples, "shutter_frames": render.motion_blur_shutter}
(out / "stage.json").write_text(json.dumps(proof, indent=2) + "\n")
print("Staged 96 poses", [v["applied_dolly"] for v in framing.values()])
