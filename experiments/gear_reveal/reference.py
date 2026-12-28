"""How close is a delivered frame to the picture that far more samples would give?

Each crop is rendered again without a denoiser, twice, with two independent seeds. Their
own noise is independent too, so it drops out of the error. Their difference shows the
floor: what is left of noise in the mean of both. Neighbouring frames of one crop also show
flicker: how far the change from one to the next is from the change without noise.

python -m experiments.gear_reveal.reference TAKE_DIR OUT --crop teeth:92-96:300:420 [--samples 512]
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal.keys import digest
from experiments.gear_reveal.render import frames, hold
from experiments.gear_reveal.store import Store, sha256

SIZE = (480, 270)


def border(scene, crop):
    """Render nothing but the crop."""
    _, _, x, y = crop
    r = scene.render
    width, height = r.resolution_x, r.resolution_y
    r.use_border = r.use_crop_to_border = True
    r.border_min_x, r.border_max_x = x / width, (x + SIZE[0]) / width
    r.border_min_y, r.border_max_y = 1 - (y + SIZE[1]) / height, 1 - y / height


def render(take, crop, out, samples, seed):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene, c = bpy.context.scene, bpy.context.scene.cycles
    border(scene, crop)
    hold(scene, samples)
    c.seed, c.use_adaptive_sampling = seed, False
    scene.use_nodes = False  # No denoiser.
    scene.frame_set(crop[1])
    scene.render.filepath = str(Path(out).resolve())
    bpy.ops.render.render(write_still=True)


def error(given, one, two):
    """Distance to the noise-free picture in steps of 255."""
    return float(np.sqrt(max(0.0, np.mean((given - one) * (given - two)))))


def _blender():
    import bpy

    return [bpy.app.version_string, bpy.app.build_hash.decode()]


def frame_names(take):
    """The name of every frame, worked out from the project itself."""
    from experiments.gear_reveal.keys import take_keys

    return {row["frame"]: row["key"] for row in take_keys(take)}


def pair(take, name, crop, folder, samples):
    """Two independent references of one crop.

    Each is filed under the name of the frame, the region, samples, seed, Blender and this code.
    The name covers all that shapes the frame, so a note elsewhere in the film leaves its
    references alone. The label of the crop does not count. The store refuses a picture that
    changed since.
    """
    from experiments.gear_reveal.changes import picture

    store, out = Store(folder), []
    origin = [name, sha256(__file__), *_blender()]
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


def spots(text):
    """NAME:FRAMES:X:Y with the left upper corner in pixels, one crop for each frame."""
    name, wanted, x, y = text.split(":")
    return [(name, frame, int(x), int(y)) for frame in frames(wanted)]


def compare(crop, given, one, two, samples):
    name, frame, x, y = crop
    return {
        "crop": name,
        "frame": frame,
        "at": [x, y],
        "size": SIZE,
        "reference_samples": 2 * samples,
        "delivered_error": error(given, one, two),
        "reference_noise": float(np.sqrt(np.mean((one - two) ** 2))) / 2,
        "mean_error": float((given - (one + two) / 2).mean()),
    }


def flicker(crop, before, after):
    """What moves between two neighbouring frames although nothing in the scene does."""
    given, one, two = (b - a for a, b in zip(before, after, strict=True))
    return {
        "crop": crop[0],
        "frames": [crop[1] - 1, crop[1]],
        "real_change": error(np.zeros_like(one), one, two),
        "flicker": error(given, one, two),
    }


def main():
    from experiments.gear_reveal.changes import picture

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--crop", type=spots, action="extend", required=True, metavar="NAME:FRAMES:X:Y")
    p.add_argument("--samples", type=int, default=512)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    names = frame_names(a.take / "take.blend")
    rows, moves, last = [], [], {}
    for crop in sorted(a.crop, key=lambda c: (c[0], c[2:], c[1])):
        whole = picture(a.take / "frames" / f"{crop[1]:04d}.png")
        refs = pair(a.take / "take.blend", names[crop[1]], crop, a.out, a.samples)
        now = (cut(whole, crop), *refs)
        rows.append(compare(crop, *now, a.samples))
        place = (crop[0], *crop[2:])
        if (*place, crop[1] - 1) in last:
            moves.append(flicker(crop, last[(*place, crop[1] - 1)], now))
        last = {(*place, crop[1]): now}
    report = {"crops": rows, "neighbours": moves}
    (a.out / "reference.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
