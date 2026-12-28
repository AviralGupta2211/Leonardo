"""A late note on a material or a light, with the timing fixed and one part of the picture protected.

python -m experiments.glass_continuity.note FRAMES_DIR OUT --mist MIST --frames 97-120 \\
    --set metal=[0.62,0.36,0.24] --protect 152,152,72,48
Every frame is rendered again as a whole, because patches differ from it (see repair). A look with
two samples says where the note reaches before that time is spent. The result holds the change
inside and outside the protected box, against the frames before the note.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from experiments.glass_continuity import motion, trial
from experiments.glass_continuity.render import frames as numbers
from experiments.glass_continuity.render import shoot
from experiments.glass_continuity.scene import HERE, build, changes, load


def read(path):
    return cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(float) / 257


def main():
    import bpy

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--mist", type=Path)
    p.add_argument("--frames", default="97-120")
    p.add_argument("--set", action="append", required=True, metavar="NAME=VALUE")
    p.add_argument("--protect", required=True, help="x,y,w,h in the small picture")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    x, y, w, h = map(int, a.protect.split(","))
    note, todo = changes(a.set), numbers(a.frames)
    old, new = load(HERE / "shot.json", trial.CHEAP), load(HERE / "shot.json", trial.CHEAP | note)
    same = all(np.allclose(motion.traveller(old, f)[0], motion.traveller(new, f)[0])
               and motion.press(old, f) == motion.press(new, f) for f in range(1, old["frames"] + 1))
    looks, start = [], perf_counter()
    for shot in (old, new):
        scene = build(bpy, shot, a.mist).scene
        c = scene.cycles
        c.samples, c.use_adaptive_sampling, c.use_denoising = 2, False, False
        shoot(scene, todo[0], a.out / "look.png")
        looks.append(read(a.out / "look.png"))
    reach = np.abs(looks[0] - looks[1]).max(2) > 0
    look = perf_counter() - start
    scene, start = build(bpy, new, a.mist).scene, perf_counter()
    for f in todo:
        shoot(scene, f, a.out / f"{f:04d}.png")
    spent, rows = perf_counter() - start, []
    for f in todo:
        d = np.abs(read(a.out / f"{f:04d}.png") - read(a.before / f"{f:04d}.png")).max(2)
        inside = d[y : y + h, x : x + w].copy()
        d[y : y + h, x : x + w] = 0
        rows.append([float(inside.mean()), float(np.percentile(inside, 99)), float(d.max())])
    rows = np.array(rows)
    print(json.dumps({
        "note": note, "frames": [todo[0], todo[-1]], "timing_unchanged": bool(same),
        "share_reached": round(float(reach.mean()), 3),
        "share_reached_in_box": round(float(reach[y : y + h, x : x + w].mean()), 3),
        "protected_mean": round(rows[:, 0].mean(), 2),
        "protected_p99": round(rows[:, 1].max(), 1), "outside_max": round(rows[:, 2].max(), 1),
        "seconds_look": round(look, 1), "seconds_render": round(spent, 1)}, indent=1))


if __name__ == "__main__":
    main()
