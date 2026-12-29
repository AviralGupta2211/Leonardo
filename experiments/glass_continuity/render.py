"""Render frames of a take on the CPU. Frames that are already there stay.

python -m experiments.glass_continuity.render TAKE.blend OUT --frames 1-192 [--scale 50]
"""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter


def frames(text):
    out = []
    for part in text.split(","):
        span, _, step = part.partition("/")
        a, _, b = span.partition("-")
        out.extend(range(int(a), int(b or a) + 1, int(step or 1)))
    return list(dict.fromkeys(out))


def shoot(scene, frame, path):
    import bpy

    start = perf_counter()
    scene.frame_set(frame)
    part = Path(path).with_name(f"part-{os.getpid()}.png").resolve()
    scene.render.filepath = str(part)
    bpy.ops.render.render(write_still=True)
    os.replace(part, path)
    return round(perf_counter() - start, 2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frames", default="1")
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--samples", type=int)
    a = p.parse_args()
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(a.take.resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.render.resolution_percentage = a.scale
    if a.samples:
        scene.cycles.samples = a.samples
    a.out.mkdir(parents=True, exist_ok=True)
    for f in frames(a.frames):
        path = a.out / f"{f:04d}.png"
        if not path.exists():
            spent = shoot(scene, f, path)
            with (a.out / "times.jsonl").open("a") as log:
                log.write(json.dumps({"frame": f, "s": spent}) + "\n")


if __name__ == "__main__":
    main()
