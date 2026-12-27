"""How close is a delivered frame to the picture that far more samples would give?

Each crop is rendered again without a denoiser, twice, with two independent seeds. The two
differ by the noise that is still left in them. That is the floor of the measurement.

python -m experiments.gear_reveal.reference TAKE_DIR OUT --crop teeth:96:300:420 [--samples 512]
"""

import argparse
import json
from pathlib import Path

import numpy as np

SIZE = (480, 270)


def render(take, crop, out, samples, seed, denoise):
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
    c.use_denoising = denoise
    scene.frame_set(frame)
    r.filepath = str(Path(out).resolve())
    bpy.ops.render.render(write_still=True)


def rmse(a, b):
    return float(np.sqrt(np.mean((a - b) ** 2)))


def main():
    from experiments.gear_reveal.changes import picture

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--crop", action="append", required=True, metavar="NAME:FRAME:X:Y")
    p.add_argument("--samples", type=int, default=512)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for text in a.crop:
        name, *numbers = text.split(":")
        crop = (name, *map(int, numbers))
        _, frame, x, y = crop
        pair = []
        for seed in (1001, 2002):
            path = a.out / f"{name}-{seed}.png"
            if not path.exists():
                render(a.take / "take.blend", crop, path, a.samples, seed, False)
            pair.append(picture(path))
        truth = (pair[0] + pair[1]) / 2
        whole = picture(a.take / "frames" / f"{frame:04d}.png")
        given = whole[y : y + SIZE[1], x : x + SIZE[0]]
        rows.append(
            {
                "crop": name,
                "frame": frame,
                "at": [x, y],
                "size": SIZE,
                "reference_samples": 2 * a.samples,
                "delivered_rmse": rmse(given, truth),
                "reference_noise_rmse": rmse(*pair) / 2,
                "mean_error": float((given - truth).mean()),
            }
        )
    (a.out / "reference.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
