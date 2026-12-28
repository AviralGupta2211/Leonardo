"""Blender 4.5 entry point for a relocatable, editable 240-picture shoot.

All sources are local. No scripts, plug-ins or extra files travel with the
saved scene. Reopening with Python disabled still evaluates every key.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.after_rain import flight, records
from experiments.after_rain.records import digest, need


def maps():
    import bpy

    files = {}
    for image in bpy.data.images:
        if image.source in ("GENERATED", "VIEWER"):
            continue
        file = image.packed_file
        name = Path(image.filepath).name
        need(image.source == "FILE" and file is not None and name not in files, "unpacked map")
        files[name] = hashlib.sha256(file.data).hexdigest()
    names = {
        f"{wing}-{side}.png" for wing in ("Fore", "Hind") for side in ("Blue", "Bark", "Height")
    }
    need(set(files) == names, "wrong texture set")
    return files


def configure(scene, width, samples, threshold):
    from experiments.iris.scene import setup

    setup(scene, samples, width)
    scene.frame_end = 240
    scene.view_settings.exposure = -0.45
    scene.cycles.adaptive_threshold = threshold
    scene.cycles.adaptive_min_samples = min(samples, 32)
    scene.cycles.seed = 250
    # Only the actual shot camera survives in the render process.
    scene.render.motion_blur_shutter = 0.42


def build(root, width, samples, threshold):
    import bpy

    from experiments.after_rain import scales, setpiece
    from experiments.iris.delivery import _publish

    need(bpy.app.version[:2] == (4, 5), "Blender 4.5 required")
    need(8 <= samples <= 1024 and 0 <= threshold <= 0.1, "unsupported quality settings")
    records.fresh(root)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".rain-") as tmp:
        tmp = Path(tmp)
        stage = tmp / "Original"
        stage.mkdir(mode=0o700)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        configure(scene, width, samples, threshold)
        source = records.source_digests()
        atlas = tmp / "Patterns"
        artwork = scales.atlas(atlas, 2048)
        setpiece.specimen(atlas)
        setpiece.light(scene)
        setpiece.cameras(scene)
        scene.frame_set(145)
        need(maps() == artwork["files"], "packed texture mismatch")
        bpy.context.preferences.filepaths.save_version = 0
        owner = stage / "Scene.blend"
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(owner), copy=True, compress=True, relative_remap=False
            )
            == {"FINISHED"},
            "save failed",
        )
        need(records.source_digests() == source, "input changed while building")
        spec = {
            "version": 1,
            "blender": bpy.app.version_string,
            "sources": source,
            "scene": digest(owner),
            "maps": artwork["files"],
            "objects": len(scene.objects),
            "width": width,
            "samples": samples,
            "adaptive": threshold,
            "fps": 24,
            "clock": [1, 240],
        }
        records.write(stage / "scene.json", spec)
        identity = digest(stage / "scene.json")
        reopen(stage, identity)
        _publish(stage, root)
    print("SCENE", identity, flush=True)


def reopen(root, identity):
    import bpy

    spec = records.metadata(root, identity)
    need(bpy.app.version_string == spec["blender"], "different Blender build")
    owner = root / "Scene.blend"
    need(bpy.ops.wm.open_mainfile(filepath=str(owner), use_scripts=False) == {"FINISHED"}, "open")
    scene = bpy.context.scene
    c = scene.cycles
    r = scene.render
    need(len(scene.objects) == spec["objects"] and maps() == spec["maps"], "owner changed")
    need(len(bpy.data.libraries) == 0 and len(bpy.data.texts) == 0, "external dependencies")
    need(
        r.engine == "CYCLES"
        and r.resolution_percentage == 100
        and (r.resolution_x, r.resolution_y) == (spec["width"], spec["width"] * 9 // 16),
        "render size",
    )
    need((r.fps, r.fps_base, scene.frame_start, scene.frame_end) == (24, 1.0, 1, 240), "timeline")
    need(
        c.samples == spec["samples"]
        and math.isclose(c.adaptive_threshold, spec["adaptive"], abs_tol=1e-7)
        and c.use_adaptive_sampling
        and c.use_denoising,
        "quality",
    )
    need(r.use_motion_blur and math.isclose(r.motion_blur_shutter, 0.42, abs_tol=1e-6), "shutter")
    need(c.seed == 250 and not c.use_animated_seed, "seed")
    cameras = {m.frame: m.camera for m in scene.timeline_markers}
    need(
        len(scene.timeline_markers) == 4
        and len(set(cameras.values())) == 4
        and all(cameras[a] and cameras[a].type == "CAMERA" for a, _, _ in flight.SHOTS),
        "camera cuts",
    )
    return scene, cameras, spec


def commit(out, shot, frame, scene, identity, hardware, unit):
    import bpy

    records.fresh(out)
    proof = out.with_suffix(".json")
    records.fresh(proof)
    start = time.monotonic()
    scene.frame_set(frame)
    with tempfile.TemporaryDirectory(dir=unit, prefix=".exposure-") as pending:
        staged = Path(pending) / out.name
        scene.render.filepath = str(staged)
        need(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "exposure cancelled")
        stamp = {
            "shot": shot,
            "frame": frame,
            "manifest": identity,
            "hardware": hardware,
            "seconds": round(time.monotonic() - start, 6),
            "sha256": digest(staged),
        }
        records.write(staged.with_suffix(".json"), stamp)
        from experiments.iris.delivery import _publish

        # Publish individual files without leaving extra hard links if interrupted.
        _publish(staged, out)
        _publish(staged.with_suffix(".json"), proof)
    print("EXPOSED", json.dumps(stamp, sort_keys=True), flush=True)


def shoot(root, identity, device, requested=None):
    from experiments.iris.scene import device as setup_device

    need(not os.path.lexists(root / "release.json"), "already released")
    scene, cameras, spec = reopen(root, identity)
    scene.timeline_markers.clear()
    hardware = setup_device(scene, device)
    previous, _ = records.inventory(root, identity, spec, hardware=hardware, partial=True)
    print("HARDWARE", hardware, flush=True)
    made = 0
    for i, f in records.coordinates():
        if (i, f) in previous or (requested and f not in requested):
            continue
        shot = flight.SHOTS[i - 1][0]
        scene.camera = cameras[shot]
        out = records.plate(root, i, f)
        out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        records.physical(out.parent, "directory")
        commit(out, i, f, scene, identity, hardware, root.parent)
        made += 1
    need(records.metadata(root, identity) == spec, "source changed")
    rows, receipt = records.inventory(
        root, identity, spec, hardware=hardware, partial=bool(requested)
    )
    need(len(rows) == len(previous) + made, "concurrent change")
    print("FILM", json.dumps(receipt, sort_keys=True), flush=True)


def arguments(args):
    p = argparse.ArgumentParser()
    modes = p.add_subparsers(dest="action", required=True)
    b = modes.add_parser("build")
    b.add_argument("root", type=Path)
    b.add_argument("--width", type=int, choices=(320, 640, 960, 1280, 1920), default=1920)
    b.add_argument("--samples", type=int, default=224)
    b.add_argument("--threshold", type=float, default=0.009)
    for mode in ("verify", "render"):
        r = modes.add_parser(mode)
        r.add_argument("root", type=Path)
        r.add_argument("identity")
    r.add_argument("--device", choices=("cpu", "metal"), default="metal")
    r.add_argument("--frames", type=int, nargs="+", choices=range(1, 241), metavar="FRAME")
    return p.parse_args(args)


def main(args):
    cfg = arguments(args)
    if cfg.action == "build":
        build(cfg.root, cfg.width, cfg.samples, cfg.threshold)
    elif cfg.action == "verify":
        reopen(cfg.root, cfg.identity)
        print("VERIFIED", cfg.identity)
    else:
        shoot(cfg.root, cfg.identity, cfg.device, cfg.frames)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
