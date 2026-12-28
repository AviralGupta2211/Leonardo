"""Create and replay an original macro insert. Use trusted local Blender only."""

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

from experiments.contact_film import jewel, movement, plate
from experiments.contact_film.plate import digest, fresh, need
from experiments.iris import delivery
from experiments.iris import scene as camera


def inputs():
    here = Path(__file__).resolve().parent
    names = [here / (v + ".py") for v in ("bench", "metal", "movement", "plate", "jewel")]
    names.extend(
        [here.parent / "iris" / (v + ".py") for v in ("scene", "barrel", "diaphragm", "delivery")]
    )
    return {str(name.relative_to(here.parent)): digest(name) for name in names}


def ready(root, pin):
    plate.physical(root, folder=True)
    manifest = root / "owner.json"
    need(digest(manifest) == pin, "owner identity")
    info = plate.read(manifest)
    need(
        info["sources"] == inputs() and info["project"] == digest(root / "Insert.blend"),
        "different source or scene",
    )
    return info


def reopen(root, pin):
    import bpy

    doc = ready(root, pin)
    need(bpy.app.version_string == doc["blender"], "Blender changed")
    need(
        bpy.ops.wm.open_mainfile(
            filepath=str(root / "Insert.blend"), use_scripts=False, load_ui=False
        )
        == {"FINISHED"},
        "open",
    )
    scene = bpy.context.scene
    r = scene.render
    c = scene.cycles
    need(
        len(scene.objects) == doc["objects"]
        and not bpy.data.texts
        and not bpy.data.libraries
        and not [i for i in bpy.data.images if i.source not in {"VIEWER", "GENERATED"}],
        "dependencies",
    )
    need(
        r.engine == "CYCLES"
        and r.use_motion_blur
        and abs(r.motion_blur_shutter - 0.42) < 1e-6
        and c.samples == doc["samples"]
        and c.seed == 260
        and not c.use_animated_seed
        and c.use_adaptive_sampling
        and c.use_denoising
        and abs(c.adaptive_threshold - 0.010) < 1e-6,
        "quality",
    )
    need(
        (
            r.resolution_x,
            r.resolution_y,
            r.resolution_percentage,
            r.fps,
            r.fps_base,
            scene.frame_start,
            scene.frame_end,
        )
        == (doc["width"], doc["width"] * 9 // 16, 100, 24, 1, 1, movement.LENGTH),
        "wrong clock or gate",
    )
    for f in range(1, movement.LENGTH + 1):
        scene.frame_set(f)
        need(scene.camera.name == "Macro probe" and scene.camera.data.dof.use_dof, "camera")
        angle = scene.objects["Contact | commutator"].rotation_euler.z
        need(
            abs(math.degrees(angle) - (-9 + 29 * movement.trip(f) * doc["turn"])) < 0.0001,
            "actuator drift",
        )
        z = scene.objects["Pushrod | vertical travel"].location.z
        need(abs(z + 0.00013 * movement.trip(f)) < 1e-8, "pin drift")
    return scene, doc


def build(root, width, samples, turn):
    import bpy

    fresh(root)
    code = inputs()
    need(
        8 <= samples <= 1024 and width in (320, 640, 960, 1280, 1920) and turn in (1, -1),
        "settings",
    )
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".actuator-") as tmp:
        out = Path(tmp) / "Insert"
        out.mkdir(mode=0o700)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        camera.setup(scene, samples, width)
        scene.frame_end = movement.LENGTH
        scene.cycles.seed = 260
        scene.cycles.adaptive_threshold = 0.010
        scene.view_settings.exposure = -0.85
        jewel.hero(scene, movement.pass_by(), turn)
        scene.frame_set(32)
        bpy.context.preferences.filepaths.save_version = 0
        project = out / "Insert.blend"
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(project), relative_remap=False, copy=True, compress=True
            )
            == {"FINISHED"},
            "save",
        )
        plate.write(
            out / "owner.json",
            {
                "project": digest(project),
                "blender": bpy.app.version_string,
                "objects": len(scene.objects),
                "width": width,
                "samples": samples,
                "turn": turn,
                "sources": code,
            },
        )
        pin = digest(out / "owner.json")
        reopen(out, pin)
        delivery._publish(out, root)
    print("INSERT", pin, flush=True)
    return pin


def make(root, pin, mode, subset):
    import bpy

    scene, doc = reopen(root, pin)
    hardware = camera.device(scene, mode)
    folder = root / "Pictures"
    folder.mkdir(mode=0o700, exist_ok=True)
    plate.physical(folder, folder=True)
    names = set()
    for f in range(1, movement.LENGTH + 1):
        frame = folder / f"{f:04d}.png"
        stamp = frame.with_suffix(".json")
        if os.path.lexists(frame) or os.path.lexists(stamp):
            log = plate.read(stamp)
            need(
                log["input"] == pin
                and log["frame"] == f
                and log["image"] == digest(frame)
                and 0 < log["seconds"] < 3600
                and log["hardware"] == hardware,
                "changed image",
            )
        elif subset is None or f in subset:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".photo-") as work:
                pending = Path(work) / frame.name
                scene.frame_set(f)
                scene.render.filepath = str(pending)
                start = monotonic()
                need(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "render cancelled")
                log = {
                    "input": pin,
                    "hardware": hardware,
                    "frame": f,
                    "seconds": round(monotonic() - start, 6),
                    "image": digest(pending),
                }
                record = pending.with_suffix(".json")
                plate.write(record, log)
                delivery._publish(pending, fresh(frame))
                delivery._publish(record, fresh(stamp))
                print("PICTURE", json.dumps(log), flush=True)
        else:
            continue
        names.update([stamp.name, frame.name])
    need({p.name for p in folder.iterdir()} == names and ready(root, pin) == doc, "shot changed")
    print("COUNT", len(names) // 2, flush=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--samples", type=int, default=192)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--device", choices=("metal", "cpu"), default="metal")
    parser.add_argument(
        "--frames", type=int, nargs="+", choices=range(1, movement.LENGTH + 1), metavar="N"
    )
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.absolute()
    pin = args.owner or build(root, args.width, args.samples, -1 if args.reverse else 1)
    if args.verify:
        reopen(root, pin)
        print("VERIFIED", pin)
    else:
        make(root, pin, args.device, args.frames)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
