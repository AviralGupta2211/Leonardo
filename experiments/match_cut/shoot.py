"""Photograph one trusted, self-authored match cut with Blender Cycles."""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from time import monotonic

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.contact_film import stock
from experiments.contact_film.plate import digest, fresh, need, physical, read, write
from experiments.iris import delivery
from experiments.match_cut import direct


def sources():
    from experiments.contact_film import bench

    return {
        **bench.inputs(),
        **{
            name: digest(Path(__file__).resolve().with_name(name + ".py"))
            for name in ("direct", "studio", "shoot")
        },
    }


def reopen(root, seal):
    import bpy

    from experiments.match_cut import studio

    physical(root, folder=True)
    need(digest(root / "take.json") == seal, "owner")
    doc = read(root / "take.json")
    file = root / "Detail.blend"
    need(doc["code"] == sources() and digest(file) == doc["project"], "inputs")
    need(doc["blender"] == bpy.app.version_string, "version")
    need(
        bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False)
        == {"FINISHED"},
        "open",
    )
    scene = bpy.context.scene
    need(
        not bpy.data.texts
        and not bpy.data.libraries
        and len(scene.objects) == doc["count"]
        and all(i.source in {"VIEWER", "GENERATED"} for i in bpy.data.images),
        "dependencies",
    )
    r = scene.render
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
        == (doc["width"], doc["width"] * 9 // 16, 100, 24, 1, 1, direct.DETAIL),
        "settings",
    )
    need(
        r.engine == "CYCLES"
        and scene.cycles.samples == doc["samples"]
        and r.use_motion_blur
        and abs(r.motion_blur_shutter - 0.42) < 1e-6
        and scene.camera.data.dof.use_dof
        and scene.cycles.seed == 263
        and r.image_settings.color_depth == "16",
        "exposure",
    )
    need(studio.survey(scene) == doc["projection"], "projection changed")
    return scene, doc


def create(root, width, samples):
    import bpy

    from experiments.iris import scene as camera
    from experiments.match_cut import studio

    fresh(root)
    code = sources()
    need(width in (640, 960, 1920) and 8 <= samples <= 512, "settings")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".detail-") as tmp:
        stage = Path(tmp) / "Close"
        stage.mkdir(mode=0o700)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        camera.setup(scene, samples, width)
        scene.cycles.seed = 263
        scene.frame_end = direct.DETAIL
        scene.cycles.adaptive_threshold = 0.010
        scene.view_settings.exposure = -0.79
        studio.build(scene)
        projection = studio.survey(scene)
        scene.frame_set(14)
        bpy.context.preferences.filepaths.save_version = 0
        file = stage / "Detail.blend"
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(file), copy=True, compress=True, relative_remap=False
            )
            == {"FINISHED"},
            "save",
        )
        write(
            stage / "take.json",
            {
                "blender": bpy.app.version_string,
                "project": digest(file),
                "code": code,
                "count": len(scene.objects),
                "width": width,
                "samples": samples,
                "projection": projection,
            },
        )
        seal = digest(stage / "take.json")
        reopen(stage, seal)
        delivery._publish(stage, root)
    print("DETAIL", seal, flush=True)
    return seal


def shoot(root, seal, device, subset):
    import bpy

    from experiments.iris import scene as camera

    scene, doc = reopen(root, seal)
    board = camera.device(scene, device)
    folder = root / "Pictures"
    folder.mkdir(mode=0o700, exist_ok=True)
    need(
        {p.name for p in root.iterdir()} == {"take.json", "Detail.blend", "Pictures"},
        "unexpected files",
    )
    names = stock.preflight(
        folder, seal, board, direct.DETAIL, doc["width"], 2, fields=("take", "device")
    )
    for f in range(1, direct.DETAIL + 1):
        out = folder / f"{f:04}.png"
        log = out.with_suffix(".json")
        if out.name in names or (subset is not None and f not in subset):
            continue
        fresh(out)
        fresh(log)
        with tempfile.TemporaryDirectory(dir=root.parent, prefix=".detail-") as tmp:
            path = Path(tmp) / out.name
            scene.frame_set(f)
            scene.render.filepath = str(path)
            start = monotonic()
            need(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "render")
            rec = {
                "take": seal,
                "frame": f,
                "device": board,
                "seconds": round(monotonic() - start, 6),
                "image": digest(path),
            }
            write(path.with_suffix(".json"), rec)
            delivery._publish(path, out)
            delivery._publish(path.with_suffix(".json"), log)
            print("DETAIL_FRAME", json.dumps(rec), flush=True)
        names.update([out.name, log.name])
    need(
        {v.name for v in folder.iterdir()} == names
        and digest(root / "take.json") == seal
        and doc["project"] == digest(root / "Detail.blend")
        and doc["code"] == sources(),
        "changed",
    )
    print("COUNT", len(names) // 2, flush=True)


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--owner")
    p.add_argument("--device", choices=("metal", "cpu"), default="metal")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--samples", type=int, default=192)
    p.add_argument("--frames", type=int, nargs="+", choices=range(1, direct.DETAIL + 1))
    p.add_argument("--verify", action="store_true")
    a = p.parse_args(args)
    if a.verify and a.owner is None:
        p.error("--verify requires the original --owner receipt")
    if a.owner is not None and not re.fullmatch("[0-9a-f]{64}", a.owner):
        p.error("--owner requires a lowercase SHA-256 receipt")
    root = a.root.absolute()
    seal = create(root, a.width, a.samples) if a.owner is None else a.owner
    if a.verify:
        reopen(root, seal)
        print("VERIFIED", seal)
    else:
        shoot(root, seal, a.device, a.frames)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
