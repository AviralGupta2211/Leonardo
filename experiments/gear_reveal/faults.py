"""Break a copy of a finished take in ways a careless tool could, to test the judge.

python -m experiments.gear_reveal.faults KIND TAKE_DIR OUT_DIR [--approved DIR] [--frame N]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from experiments.gear_reveal import film


def _blender(kind, take, out, frame):
    """Run one of the Blender faults below in its own process."""
    command = [sys.executable, "-m", "experiments.gear_reveal.faults", "--inside", kind]
    subprocess.run([*command, str(take), str(out), "--frame", str(frame)], check=True, stdout=-3)


def _inside(kind, take, out, frame):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    if kind == "unchanged":
        # The approved project claims to be the revision.
        scene["leo_shot"] = json.dumps(json.loads(Path(out).with_suffix(".json").read_text()))
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(out).resolve()), compress=True)
        return
    old, new = (bpy.data.objects["output | " + name] for name in ("before", "after"))
    if kind == "drift":
        new.rotation_euler.z += 0.004
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(out).resolve()), compress=True)
        return
    # The lens sees the new web. Mirrors, shadows and bounces still see the old one.
    for obj in (old, new):
        obj.animation_data_clear()
        obj.hide_render = obj.hide_viewport = False
    old.visible_camera = False
    new.visible_diffuse = new.visible_glossy = new.visible_shadow = False
    new.visible_transmission = False
    scene.frame_set(frame)
    scene.render.filepath = str(Path(out).resolve())
    bpy.ops.render.render(write_still=True)


def _place(source, dest):
    """Replace a file without touching the one it may be linked to."""
    part = dest.with_name("part-" + dest.name)
    shutil.copyfile(source, part)
    os.replace(part, dest)


def _shift(source, dest, samples):
    with wave.open(str(source)) as f:
        form, data = f.getparams(), np.frombuffer(f.readframes(f.getnframes()), "<i2")
    moved = np.roll(data.reshape(-1, 2), samples, 0)
    part = dest.with_name("part-" + dest.name)
    with wave.open(str(part), "wb") as f:
        f.setparams(form)
        f.writeframes(moved.tobytes())
    os.replace(part, dest)


KINDS = ("stale", "old-frame", "repeat", "drift", "unchanged", "click", "click-film")


def plant(kind, take, out, approved=None, frame=62):
    """Copy the take and break it. Film and frames agree again afterwards."""
    take, out = Path(take), Path(out)
    shutil.copytree(take, out, copy_function=os.link)
    shot = json.loads((out / "shot.json").read_text())
    picture = out / "frames" / f"{frame:04d}.png"
    sound = out / "sound" / "mix.wav"
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        if kind == "stale":
            _blender(kind, take / "take.blend", work / "bad.png", frame)
            _place(work / "bad.png", picture)
        elif kind == "old-frame":
            _place(Path(approved) / "frames" / picture.name, picture)
        elif kind == "repeat":
            _place(take / "frames" / f"{frame - 1:04d}.png", picture)
        elif kind == "drift":
            _blender(kind, take / "take.blend", work / "bad.blend", frame)
            _place(work / "bad.blend", out / "take.blend")
        elif kind == "unchanged":
            (work / "bad.json").write_text(json.dumps(shot))
            _blender(kind, Path(approved) / "take.blend", work / "bad.blend", frame)
            _place(work / "bad.blend", out / "take.blend")
            for old in sorted((Path(approved) / "frames").glob("*.png")):
                _place(old, out / "frames" / old.name)
        elif kind in ("click", "click-film"):
            _shift(sound, work / "late.wav", 480)
            if kind == "click":
                _place(work / "late.wav", sound)
        else:
            raise ValueError("Unknown fault")
        film.picture_track(out / "frames", shot, work / "picture.mp4")
        heard = work / "late.wav" if kind == "click-film" else sound
        film.join(work / "picture.mp4", heard, out / "film.mp4")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=KINDS)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--approved", type=Path)
    p.add_argument("--frame", type=int, default=62)
    p.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.inside:
        _inside(a.kind, a.take, a.out, a.frame)
    else:
        plant(a.kind, a.take, a.out, a.approved, a.frame)
