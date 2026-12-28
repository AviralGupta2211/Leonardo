"""An independently relightable 3D element for the moving life-size shot.

Keep image translation and photographic blur separate. The physical camera in
this file owns the observed tilt and roll. The dial and pin respond to the
contact, not the operator's thumb mask.
"""

import argparse
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from time import monotonic

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.contact_film import bench, jewel, plate
from experiments.contact_film.plate import digest, fresh, need, read, write
from experiments.iris import delivery
from experiments.iris import scene as camera

N = 142
HEIGHT = 0.36
GATE = 15.0


def instructions(path, pin):
    file = path / "solve.json"
    need(digest(file) == pin, "study changed")
    plan = read(file)
    here = Path(__file__).resolve().parent
    need(
        plan["source"] == plate.SOURCE
        and plan["code"]
        == {k: digest(here / (k + ".py")) for k in ("plate", "track", "observe", "fitting")},
        "solve version",
    )
    need([x["frame"] for x in plan["poses"]] == list(range(1, N + 1)), "incomplete camera path")
    # Blender has no OpenCV here. Validate every field used for camera construction
    # locally. A full observer and holdout replay runs again before compositing.
    required = {"license.json", "tracks.json", "observations.json", "held.json"}
    need(
        set(plan["files"]) == required
        and all(digest(path / k) == plan["files"][k] for k in required),
        "study evidence",
    )
    timeline = plate.conform(plan["timestamps_ms"])
    active = False
    events = plan["cues"]
    need(len(events) == 6, "cue count")
    last = 0
    for index, (f, kind) in enumerate(events):
        need(
            type(f) is int and last < f <= N and kind == ("press", "release")[index % 2],
            "cue sequence",
        )
        last = f
    for point, when in zip(plan["poses"], timeline, strict=True):
        if when["frame"] in dict(events):
            active = not active
        need(
            all(point.get(k) == v and type(point.get(k)) is type(v) for k, v in when.items())
            and point.get("active") is active,
            "camera time",
        )
        for key, lo, hi in (
            ("ratio", 0.03, 0.35),
            ("roll_deg", -8, 8),
            ("x", 1300, 1520),
            ("y", 560, 680),
            ("width", 130, 170),
        ):
            v = point.get(key)
            need(type(v) in (float, int) and lo < v < hi, "camera bounds")
        confidence = point.get("confidence")
        need(type(confidence) in (float, int) and 0.25 <= confidence <= 1, "camera support")
        luma = point.get("metal_luma")
        need(type(luma) in (float, int) and 0 <= luma <= 1, "camera luma")
    return plan["poses"]


def code():
    return {**bench.inputs(), "contact_film/element.py": digest(Path(__file__).resolve())}


def animation(scene, rows, turn):
    p, _, w, s, cam, _ = jewel.assets(scene, False)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = GATE * 0.001
    cam.data.dof.use_dof = False
    for point in rows:
        t = point["frame"]
        u = math.asin(point["ratio"])
        xyz = (0, -100 * math.cos(u), HEIGHT + 100 * math.sin(u))
        jewel.view(cam, (0, 0, HEIGHT), xyz, point["roll_deg"])
        for name in ("location", "rotation_quaternion"):
            cam.keyframe_insert(name, frame=t)
        jewel.stroke(w, s, p, t, 0.978 if point["active"] else 0.0, turn)
    # A broad highlight across the wall of the mount, as on the photographed lip.
    jewel.metal.light("White card", (-2, -22, 1.6), (0, 0, 0.1), 21, 9, 0.012, (1, 0.875, 0.68))


def reopen(root, seal, pin, rows):
    import bpy

    plate.physical(root, folder=True)
    file = root / "object.json"
    need(digest(file) == seal, "element changed")
    doc = read(file)
    scene_file = root / "Live.blend"
    need(
        doc["study"] == pin and doc["code"] == code() and doc["project"] == digest(scene_file),
        "study, camera or source",
    )
    need(doc["blender"] == bpy.app.version_string, "Blender changed")
    need(
        bpy.ops.wm.open_mainfile(filepath=str(scene_file), load_ui=False, use_scripts=False)
        == {"FINISHED"},
        "open",
    )
    scene = bpy.context.scene
    need(
        not bpy.data.texts
        and not bpy.data.libraries
        and all(i.source in ("VIEWER", "GENERATED") for i in bpy.data.images),
        "dependencies",
    )
    r = scene.render
    need(
        (
            scene.frame_start,
            scene.frame_end,
            r.fps,
            r.fps_base,
            r.resolution_percentage,
            r.resolution_x,
            r.resolution_y,
        )
        == (1, N, 24, 1, 100, doc["width"], doc["width"] * 9 // 16),
        "clock or size",
    )
    need(
        r.film_transparent
        and r.image_settings.color_mode == "RGBA"
        and r.image_settings.color_depth == "16"
        and r.engine == "CYCLES"
        and scene.cycles.samples == doc["samples"]
        and not r.use_motion_blur,
        "quality",
    )
    cam = scene.camera
    need(cam.data.type == "ORTHO" and abs(cam.data.ortho_scale * 1000 - GATE) < 1e-5, "gate")
    for entry in rows:
        scene.frame_set(entry["frame"])
        rot = cam.rotation_quaternion.to_matrix()
        # Object-space X projects horizontally at zero roll. A camera roll
        # rotates the image clockwise in upper-left-origin coordinates.
        roll = math.degrees(math.atan2(-rot[0][1], rot[0][0]))
        need(
            abs(roll - entry["roll_deg"]) < 0.001 and abs(rot[2][2] - entry["ratio"]) < 1e-5,
            "projection",
        )
        amount = 0.978 if entry["active"] else 0.0
        angle = scene.objects["Contact | commutator"].rotation_euler.z
        z = scene.objects["Pushrod | vertical travel"].location.z
        need(
            abs(math.degrees(angle) - (-9 + 29 * amount * doc["turn"])) < 0.0001
            and abs(z + 0.00013 * amount) < 1e-8,
            "stroke",
        )
    return scene, doc


def build(root, pin, rows, width, samples, turn):
    import bpy

    fresh(root)
    need(turn in (-1, 1) and 8 <= samples <= 512 and width in (320, 384, 512, 640), "configuration")
    inputs = code()
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".living-") as tmp:
        out = Path(tmp) / "Object"
        out.mkdir(mode=0o700)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        camera.setup(scene, samples, width)
        scene.frame_end = N
        scene.cycles.seed = 260
        scene.render.use_motion_blur = False
        scene.render.film_transparent = True
        scene.render.image_settings.color_mode = "RGBA"
        scene.view_settings.exposure = -0.9
        animation(scene, rows, turn)
        scene.frame_set(1)
        scene_file = out / "Live.blend"
        bpy.context.preferences.filepaths.save_version = 0
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(scene_file), relative_remap=False, copy=True, compress=True
            )
            == {"FINISHED"},
            "save",
        )
        write(
            out / "object.json",
            {
                "study": pin,
                "code": inputs,
                "project": digest(scene_file),
                "blender": bpy.app.version_string,
                "width": width,
                "samples": samples,
                "turn": turn,
            },
        )
        seal = digest(out / "object.json")
        reopen(out, seal, pin, rows)
        delivery._publish(out, root)
    print("OBJECT", seal, flush=True)
    return seal


def film(root, seal, pin, rows, mode, frames):
    import bpy

    scene, doc = reopen(root, seal, pin, rows)
    board = camera.device(scene, mode)
    out = root / "Elements"
    out.mkdir(mode=0o700, exist_ok=True)
    plate.physical(out, folder=True)
    names = set()
    for i in range(1, N + 1):
        path = out / f"{i:04d}.png"
        stamp = path.with_suffix(".json")
        if os.path.lexists(path) or os.path.lexists(stamp):
            log = read(stamp)
            need(
                log["input"] == seal
                and log["frame"] == i
                and log["hardware"] == board
                and log["image"] == digest(path)
                and 0 < log["seconds"] < 3600,
                "bad exposure",
            )
        elif frames is None or i in frames:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".part-") as tmp:
                pending = Path(tmp) / path.name
                scene.frame_set(i)
                scene.render.filepath = str(pending)
                start = monotonic()
                need(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "exposure")
                log = {
                    "input": seal,
                    "frame": i,
                    "hardware": board,
                    "seconds": round(monotonic() - start, 6),
                    "image": digest(pending),
                }
                proof = pending.with_suffix(".json")
                write(proof, log)
                delivery._publish(pending, fresh(path))
                delivery._publish(proof, fresh(stamp))
                print("ELEMENT", json.dumps(log), flush=True)
        else:
            continue
        names.update((path.name, stamp.name))
    need(
        {p.name for p in out.iterdir()} == names
        and code() == doc["code"]
        and digest(root / "object.json") == seal
        and digest(root / "Live.blend") == doc["project"],
        "changed plate or recipe",
    )
    print("COUNT", len(names) // 2, flush=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("pin")
    parser.add_argument("root", type=Path)
    parser.add_argument("--device", choices=("cpu", "metal"), default="metal")
    parser.add_argument("--width", type=int, default=384)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--frames", type=int, nargs="+", choices=range(1, N + 1), metavar="N")
    parser.add_argument("--owner")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    study, root = args.study.absolute(), args.root.absolute()
    rows = instructions(study, args.pin)
    fresh(root) if args.owner is None else plate.physical(root, folder=True)
    need(not any(p.samefile(study) for p in root.parents), "output inside study")
    seal = args.owner or build(
        root, args.pin, rows, args.width, args.samples, -1 if args.reverse else 1
    )
    if args.verify:
        reopen(root, seal, args.pin, rows)
        print("VERIFIED", seal)
    else:
        film(root, seal, args.pin, rows, args.device, args.frames)
    need(rows == instructions(study, args.pin), "camera changed")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
