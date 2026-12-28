"""Render frames of a saved take on the CPU.

python -m experiments.gear_reveal.render TAKE.blend OUT --frames 1-108 [--scale 100] [--samples N]
python -m experiments.gear_reveal.render TAKE.blend STORE --keys KEYS.json --frames 56-108
"""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter


def frames(text):
    out = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return list(dict.fromkeys(out))


def hold(scene, samples):
    """Give every frame this many samples, also where the plan has another number."""
    scene.animation_data_clear()
    scene.cycles.samples = samples


def go_to(scene, frame):
    """Go to a frame. One with other lights, parts or samples starts from scratch.

    Blender would carry some of the old scene over, and pixels would depend on the frames before.
    """

    def cast():
        return scene.cycles.samples, [o.name for o in scene.objects if not o.hide_render]

    last = cast()
    scene.frame_set(frame)
    scene.render.use_persistent_data = cast() == last


def render(take, wanted, folder, keep, scale=100, samples=None, threads=0):
    """Render frames one by one. keep(frame, picture, seconds) files each result."""
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.render.resolution_percentage = scale
    if samples:
        hold(scene, samples)
    if threads:
        scene.render.threads_mode, scene.render.threads = "FIXED", threads
    part = Path(folder).resolve() / f"part-{os.getpid()}.png"
    for frame in wanted:
        start = perf_counter()
        go_to(scene, frame)
        scene.render.filepath = str(part)
        bpy.ops.render.render(write_still=True)
        keep(frame, part, round(perf_counter() - start, 2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--keys", type=Path, help="file the frames in a store under these names")
    p.add_argument("--frames", default="1")
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--samples", type=int)
    p.add_argument("--threads", type=int, default=0)
    args = p.parse_args()
    wanted = frames(args.frames)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.keys:
        from experiments.gear_reveal.store import Store

        if args.scale != 100 or args.samples:
            p.error("The names cover size and samples. Change them in the shot.")
        store = Store(args.out)
        names = {row["frame"]: row["key"] for row in json.loads(args.keys.read_text())}
        wanted = [f for f in wanted if store.get(names[f], f) is None]

        def keep(frame, picture, seconds):
            store.put(names[frame], frame, picture, seconds)
    else:
        wanted = [f for f in wanted if not (args.out / f"{f:04d}.png").exists()]

        def keep(frame, picture, seconds):
            os.replace(picture, args.out / f"{frame:04d}.png")
            with (args.out / "times.jsonl").open("a") as f:
                f.write(json.dumps({"frame": frame, "s": seconds}) + "\n")

    render(args.take, wanted, args.out, keep, args.scale, args.samples, args.threads)


if __name__ == "__main__":
    main()
