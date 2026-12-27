"""How close is a delivered frame to the picture that far more samples would give?

Each crop is rendered again without a denoiser, twice, with two independent seeds. Their
own noise is independent too, so it drops out of the error. Their difference shows the
floor: what is left of noise in the mean of both.

python -m experiments.gear_reveal.reference TAKE_DIR OUT --crop teeth:96:300:420 [--samples 512]
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal.keys import digest
from experiments.gear_reveal.store import Store, sha256

SIZE = (480, 270)


def render(take, crop, out, samples, seed):
    import bpy

    _, frame, x, y = crop
    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    r, c = scene.render, scene.cycles
    width, height = r.resolution_x, r.resolution_y
    r.use_border = r.use_crop_to_border = True
    r.border_min_x, r.border_max_x = x / width, (x + SIZE[0]) / width
    r.border_min_y, r.border_max_y = 1 - (y + SIZE[1]) / height, 1 - y / height
    c.samples, c.seed, c.use_adaptive_sampling = samples, seed, False
    scene.use_nodes = False  # No denoiser.
    scene.frame_set(frame)
    r.filepath = str(Path(out).resolve())
    bpy.ops.render.render(write_still=True)


def error(given, one, two):
    """Distance to the noise-free picture in steps of 255."""
    return float(np.sqrt(max(0.0, np.mean((given - one) * (given - two)))))


def _blender():
    import bpy

    return [bpy.app.version_string, bpy.app.build_hash.decode()]


def pair(take, crop, folder, samples):
    """Two independent references of one crop.

    Each is filed under the project, frame, region, samples, seed, Blender and this code. The
    label of the crop does not count. The store refuses a picture that changed since.
    """
    from experiments.gear_reveal.changes import picture

    store, out = Store(folder), []
    origin = [sha256(take), sha256(__file__), *_blender()]
    for seed in (1001, 2002):
        key = digest([origin, crop[1:], SIZE, samples, seed])
        if store.get(key, crop[1]) is None:
            part = store.root / "part.png"
            start = perf_counter()
            render(take, crop, part, samples, seed)
            store.put(key, crop[1], part, round(perf_counter() - start, 2))
        out.append(picture(store.picture(key)))
    return out


def cut(whole, crop):
    _, _, x, y = crop
    return whole[y : y + SIZE[1], x : x + SIZE[0]]


def spot(text):
    """NAME:FRAME:X:Y with the left upper corner in pixels."""
    name, *numbers = text.split(":")
    return name, *map(int, numbers)


def main():
    from experiments.gear_reveal.changes import picture

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--crop", type=spot, action="append", required=True, metavar="NAME:FRAME:X:Y")
    p.add_argument("--samples", type=int, default=512)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for crop in a.crop:
        name, frame, x, y = crop
        one, two = pair(a.take / "take.blend", crop, a.out, a.samples)
        given = cut(picture(a.take / "frames" / f"{frame:04d}.png"), crop)
        rows.append(
            {
                "crop": name,
                "frame": frame,
                "at": [x, y],
                "size": SIZE,
                "reference_samples": 2 * a.samples,
                "delivered_error": error(given, one, two),
                "reference_noise": float(np.sqrt(np.mean((one - two) ** 2))) / 2,
                "mean_error": float((given - (one + two) / 2).mean()),
            }
        )
    (a.out / "reference.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
