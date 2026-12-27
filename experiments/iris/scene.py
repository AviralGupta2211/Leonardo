"""Author, inspect or resume a private IRIS scene, using Blender in background mode."""

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import barrel

# Each independently editable camera gets four frames of trim at both internal edges.
SHOTS = (
    (1, 60, "Signature"),
    (61, 132, "Focus"),
    (133, 204, "Pupil"),
    (205, 276, "Lock"),
    (277, 360, "Portrait"),
)


def handles(shot):
    a, b, _ = SHOTS[shot - 1]
    return range(max(1, a - 4), min(360, b + 4) + 1)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def closeup():
    data = HERE / "closeup.csv"
    if digest(data) != "7e432604e4458c1d133256310cb93f2e03488db9ca579506b4bc29513df7c0b6":
        raise ValueError("camera data changed")
    with data.open(encoding="ascii") as file:
        rows = list(csv.reader(file))
    if rows[0] != ["x", "y", "z", "rx", "ry", "rz"] or len(rows) != 81:
        raise ValueError("expected 80 samples of six channels")
    samples = []
    for row in rows[1:]:
        values = tuple(int(x) for x in row)
        if len(values) != 6 or max(map(abs, values)) > 100_000:
            raise ValueError("motion outside the numeric subset")
        samples.append(Vector(values))
    return samples


def setup(scene, samples, width):
    scene.frame_start, scene.frame_end = 1, 360
    r = scene.render
    r.engine = "CYCLES"
    r.fps = 24
    r.fps_base = 1
    r.resolution_x = width
    r.resolution_y = width * 9 // 16
    r.resolution_percentage = 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "16"
    r.image_settings.compression = 18
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.42
    r.use_persistent_data = True
    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.012
    c.adaptive_min_samples = min(24, samples)
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.denoising_prefilter = "ACCURATE"
    c.max_bounces = 5
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transparent_max_bounces = 12
    c.sample_clamp_indirect = 7
    c.use_animated_seed = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -1.35
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"


def cameras(scene, gain):
    track = closeup()
    for i, (a, b, name) in enumerate(SHOTS, 1):
        title = f"{i:02d}   /   {name}"
        cam = barrel.attach(title, bpy.data.cameras.new(title))
        cam.rotation_mode = "QUATERNION"
        d = cam.data
        d.sensor_width = 36
        d.clip_start, d.clip_end = 0.001, 10
        d.dof.use_dof = True
        d.dof.aperture_blades = 9
        d.dof.aperture_fstop = (25, 27, 27, 24, 40)[i - 1]
        mark = scene.timeline_markers.new(title, frame=a)
        mark.camera = cam
        if i == 2:
            # A separate local transform can be muted without touching the dolly.
            motion = barrel.attach("Operator   /   CC0 closeup")
            motion.rotation_mode = "QUATERNION"
            cam.parent = motion
            base = motion
        else:
            base = cam
        for frame in handles(i):
            t = (frame - a) / (b - a)
            e = t * t * (3 - 2 * t)
            if i == 1:
                pos = (-36 + 52 * t, -42, 132 - 10 * e)
                target = (-10 + 16 * t, 29 - 10 * e, 22)
                span = 48 + 22 * e
                roll = -12 + 16 * t
            elif i == 2:
                pos = (-38 + 57 * t, -129, 5 - 20 * t)
                target = (-6 + 12 * t, -38.9, -1.5 - 10 * e)
                span = 55 - 9 * e
                roll = 15 - 19 * e
                delta = (track[frame - 57] - track[0]) * gain
                cam.location = Vector(delta[:3]) * 1e-6
                cam.rotation_quaternion = Euler(tuple(v * 1e-6 for v in delta[3:])).to_quaternion()
                cam.keyframe_insert("location", frame=frame)
                cam.keyframe_insert("rotation_quaternion", frame=frame)
            elif i == 3:
                pos = (0, -9 + 7 * t, 121 - 10 * math.sin(math.pi * t))
                target = (0, 0, 0)
                span = 77 - 32 * math.sin(math.pi * t)
                roll = -11 + 24 * e
            elif i == 4:
                angle = math.radians(45 - 63 * t)
                pos = (149 * math.sin(angle), -149 * math.cos(angle), -17 + 45 * t)
                target = (16 - 22 * t, -38, -24 + 9 * e)
                span = 69 + 29 * e
                roll = 22 - 33 * e
            else:
                pos = (95 - 79 * t, -238, 196 - 43 * t)
                target = (0, 0, -7)
                span = 204 + 22 * e
                roll = 0
                d.shift_x = 0.191
            base.location = barrel.mm(pos)
            back = base.location - barrel.mm(target)
            base.rotation_quaternion = barrel.rotation(back, roll)
            d.lens = 36 * back.length * 1000 / span
            d.dof.focus_distance = back.length - (0.017 if i == 5 else 0)
            for key in ("location", "rotation_quaternion"):
                base.keyframe_insert(key, frame=frame)
            d.keyframe_insert("lens", frame=frame)
            d.dof.keyframe_insert("focus_distance", frame=frame)
    scene.frame_set(1)
    scene.camera = scene.timeline_markers[0].camera


def build(root, args):
    root.mkdir(mode=0o700)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    setup(scene, args.samples, args.width)
    barrel.assembly()
    barrel.studio(scene)
    cameras(scene, args.gain)
    scene.frame_set(327)
    bpy.context.preferences.filepaths.save_version = 0
    path = root / "Scene.blend"
    if bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True) != {"FINISHED"}:
        raise RuntimeError("scene save failed")
    report = {
        "blender": bpy.app.version_string,
        "sha256": digest(path),
        "width": args.width,
        "samples": args.samples,
        "gain": args.gain,
        "objects": len(scene.objects),
        "sources": {
            n: digest(HERE / n) for n in ("scene.py", "diaphragm.py", "barrel.py", "closeup.csv")
        },
    }
    with (root / "scene.json").open("x") as f:
        json.dump(report, f, indent=2)


def device(scene, mode):
    if mode == "cpu":
        scene.cycles.device = "CPU"
        return "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type == "METAL"
    active = [d.name for d in prefs.devices if d.use]
    if not active:
        raise RuntimeError("no Metal device")
    scene.cycles.device = "GPU"
    return ", ".join(active)


def expose(scene, out, receipt, source, hardware, shot, frame):
    # Interrupted renders stay in a staging directory. Never replace a plate or a receipt.
    then = time.monotonic()
    scene.frame_set(frame)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".exposing-") as temp:
        staged = Path(temp) / out.name
        scene.render.filepath = str(staged)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise RuntimeError("render cancelled")
        record = {
            "shot": shot,
            "frame": frame,
            "seconds": round(time.monotonic() - then, 4),
            "hardware": hardware,
            "sha256": digest(staged),
            "scene": source,
        }
        data = staged.with_suffix(".json")
        data.write_text(json.dumps(record), encoding="ascii")
        os.link(staged, out)
        os.link(data, receipt)
    print("EXPOSED", record, flush=True)


def render(root, args):
    path = root / "Scene.blend"
    manifest = root / "scene.json"
    if manifest.is_symlink():
        raise ValueError("linked manifest")
    info = json.loads(manifest.read_text())
    if path.is_symlink() or digest(path) != info["sha256"]:
        raise ValueError("original scene changed")
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    scene = bpy.context.scene
    cams = {m.frame: m.camera for m in scene.timeline_markers}
    if sorted(cams) != [s[0] for s in SHOTS] or any(c is None for c in cams.values()):
        raise ValueError("invalid shot cameras")
    print("IRIS", info, flush=True)
    if args.action == "inspect":
        return
    if info["blender"] != bpy.app.version_string:
        raise ValueError("change of renderer requires a new take")
    scene.timeline_markers.clear()
    hardware = device(scene, args.device)
    for shot, (start, end, _) in enumerate(SHOTS, 1):
        folder = root / "Plates" / f"{shot:02d}"
        scene.camera = cams[start]
        for frame in handles(shot):
            if args.frames and (frame not in args.frames or not start <= frame <= end):
                continue
            out = folder / f"{frame:04d}.png"
            receipt = out.with_suffix(".json")
            if folder.parent.is_symlink() or folder.is_symlink():
                raise ValueError("linked plates")
            folder.mkdir(parents=True, exist_ok=True)
            if out.is_symlink() or receipt.is_symlink():
                raise ValueError("linked frame")
            if out.exists() or receipt.exists():
                recorded = json.loads(receipt.read_text())
                if (
                    recorded["sha256"] != digest(out)
                    or recorded["scene"] != info["sha256"]
                    or (recorded["shot"], recorded["frame"]) != (shot, frame)
                ):
                    raise ValueError(f"stale plate {shot} / {frame}")
                continue
            expose(scene, out, receipt, info["sha256"], hardware, shot, frame)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=("make", "render", "inspect", "proof"))
    cli.add_argument("directory", type=Path)
    cli.add_argument("--samples", default=144, type=int, choices=range(1, 513), metavar="N")
    cli.add_argument("--width", default=1920, type=int, choices=(640, 960, 1280, 1920))
    cli.add_argument("--gain", default=0.012, type=float)
    cli.add_argument("--device", choices=("cpu", "metal"), default="metal")
    cli.add_argument("--frames", nargs="+", type=int, choices=range(1, 361), metavar="FRAME")
    args = cli.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    root = args.directory.absolute()
    if root.is_symlink() or not 0 <= args.gain <= 0.05:
        cli.error("linked output or motion outside rehearsal bounds")
    if args.action in {"make", "proof"}:
        build(root, args)
    if args.action != "make":
        render(root, args)


if __name__ == "__main__":
    main()
