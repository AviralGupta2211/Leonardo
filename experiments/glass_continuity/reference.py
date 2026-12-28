"""Delivered pixels against a converged reference, on the hardest parts of one frame.

python -m experiments.glass_continuity.reference TAKE.blend FRAMES_DIR OUT --frame 122
The reference has 1024 samples, 32 bounces, no clamping and no blur, without a denoiser, from two
seeds. Their distance to each other says how far the reference itself can be trusted. The ordinary
render is the same scene with Blender's default Cycles settings and the delivery's sample limit.
Caustics stay off in the reference as in the delivery, so light focused by the glass is not judged.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

CROPS = {"neck": [640, 340, 240, 180], "liquid line": [530, 540, 240, 180],
         "heavy base": [540, 800, 240, 180], "mist": [1000, 170, 240, 180]}


def crop(scene, box, path):
    """One box of the frame, in 16 bits. A box that is already there stays."""
    import bpy

    r = scene.render
    x, y, w, h = box
    if path.exists():
        return cv2.imread(str(path), cv2.IMREAD_UNCHANGED)[:h, :w], 0.0
    r.use_border = r.use_crop_to_border = True
    r.border_min_x, r.border_max_x = x / 1920, (x + w) / 1920
    r.border_min_y, r.border_max_y = 1 - (y + h) / 1080, 1 - y / 1080
    r.filepath = str(path.resolve())
    start = perf_counter()
    bpy.ops.render.render(write_still=True)
    # Blender can round a border up by one pixel.
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)[:h, :w]
    return image, round(perf_counter() - start, 1)


def truth(c, seed):
    c.samples, c.use_adaptive_sampling, c.use_denoising, c.seed = 1024, False, False, seed
    c.max_bounces = c.transmission_bounces = 32
    c.glossy_bounces, c.diffuse_bounces, c.transparent_max_bounces = 16, 4, 64
    c.sample_clamp_indirect, c.blur_glossy, c.volume_step_rate = 0.0, 0.0, 1.0
    c.volume_max_steps = 1024


def ordinary(c, samples):
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.seed = samples, True, 0.01, 0
    c.adaptive_min_samples, c.use_denoising = 0, True
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 12, 4, 4, 12
    c.transparent_max_bounces, c.volume_bounces = 8, 0
    c.caustics_reflective = c.caustics_refractive = True
    c.sample_clamp_indirect, c.blur_glossy, c.volume_step_rate = 10.0, 1.0, 1.0
    c.use_light_tree = True


def apart(a, b):
    d = (a.astype(float) - b.astype(float)) / 257
    return {"rms": round(float(np.sqrt((d**2).mean())), 2),
            "p99": round(float(np.percentile(np.abs(d), 99)), 1), "mean": round(float(d.mean()), 2)}


def main():
    import bpy

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path)
    p.add_argument("frames", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frame", type=int, default=122)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(a.take.resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.frame_set(a.frame)
    samples = scene.cycles.samples
    done = cv2.imread(str(a.frames / f"{a.frame:04d}.png"), cv2.IMREAD_UNCHANGED)
    got, rows, board = {}, [], []
    for name, (x, y, w, h) in CROPS.items():
        got[name] = {"delivered": done[y : y + h, x : x + w]}
    for how, seed in (("ordinary", 0), ("one", 11), ("two", 47)):
        ordinary(scene.cycles, samples) if how == "ordinary" else truth(scene.cycles, seed)
        for name, box in CROPS.items():
            got[name][how], spent = crop(scene, box, a.out / f"{name.replace(' ', '-')}-{how}.png")
            print(name, how, spent, flush=True)
    for name, g in got.items():
        mean = (g["one"].astype(float) + g["two"]) / 2
        rows.append({"crop": name, "box": CROPS[name], "seeds": apart(g["one"], g["two"]),
                     "delivered": apart(g["delivered"], mean),
                     "ordinary": apart(g["ordinary"], mean)})
        print(json.dumps(rows[-1]), flush=True)
        board.append(np.hstack([mean, g["delivered"], g["ordinary"]]) / 257)
    cv2.imwrite(str(a.out / "crops.png"), np.vstack(board).astype(np.uint8))
    (a.out / "reference.json").write_text(json.dumps({"frame": a.frame, "crops": rows}, indent=1))


if __name__ == "__main__":
    main()
