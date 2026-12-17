"""Replay the directional development screen on the first retired procedural kettle."""

import argparse
import json
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from experiments import take_aperture as aperture
from experiments import take_metrics as metrics


def screen(reference, source, offsets, config):
    t = time.perf_counter()
    frames = [13, 17, 29, 36, 48, 65, 70, 81, 92]
    refs = [metrics._read(reference / f"frame_{i:04d}.png") for i in frames]
    with Image.open(source) as im:
        pixels = np.asarray(im, dtype=np.float32)
    c = config["bend"] / 255
    weights = np.array(config["weights"], dtype=np.float32)
    rows = aperture.sample(pixels / (1 - c * pixels), 0, weights, 360).swapaxes(0, 1).copy()
    light = []
    for i in frames:
        x, y = offsets[i - 1]
        if y:
            raise ValueError("Expected horizontal development shot")
        raw = aperture.sample(rows, x, weights, 640).swapaxes(0, 1)
        light.append(raw / (1 + c * raw))
    codes = np.array(light)
    scores = []
    for scale in (12, 20, 28, 36, 48):
        for along, across in ((1, 1), (2, 0), (2, 1), (2, 2), (3, 0), (3, 1), (3, 3), (4, 2)):
            out = aperture.finish(codes, along / 16, transverse=across / 16, scale=scale)
            report = []
            for f, ref, rgb in zip(frames, refs, out, strict=True):
                image = Image.fromarray(np.clip(rgb + 0.5, 0, 255).astype(np.uint8))
                report.append(metrics._measure(f, ref, image, None)[0])
            scores.append(
                [
                    min(r["min_block_ssim"] for r in report),
                    float(np.mean([r["luma_mae"] for r in report])),
                    float(np.mean([r["ssim"] for r in report])),
                    scale,
                    along / 16,
                    across / 16,
                ]
            )
    return {
        "frames": frames,
        "layout": ["min_block_ssim", "mean_luma_mae", "mean_ssim", "scale", "moving", "stationary"],
        "rows": scores,
        "elapsed_s": time.perf_counter() - t,
    }


def run(study, recipe, out, full):
    def read(path):
        return json.loads(path.read_text())

    def write(key, payload):
        with (out / (key + ".json")).open("x") as dest:
            json.dump(payload, dest, allow_nan=False, indent=2)
            dest.write("\n")

    out.mkdir()
    learned = study / "g-procedural-learned"
    ref = study / "g-procedural-direct" / "scene"
    offsets = read(learned / "scene" / "gate.json")["offsets"]
    capture = learned / "capture.png"
    data = screen(ref, capture, offsets, read(recipe / "robust.json"))
    write("stress", data)
    print("screen", data["elapsed_s"])
    if full:
        for name, method, control in [
            ("linear", "aperture", True),
            ("compact", "aperture", False),
            ("robust", "robust", False),
            ("directional", "directional", False),
            ("disabled", "directional", True),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                config = read(recipe / (method + ".json"))
                t = time.perf_counter()
                aperture.develop(capture, Path(tmp), offsets, config, control=control)
                elapsed = time.perf_counter() - t
                report = metrics.compare(ref, Path(tmp))
                write("dev-" + name, {"seconds": elapsed, "metrics": report})
                print(name, report["min_block_ssim"], report["mean_luma_mae"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    run(args.study, Path("evidence/22-foundry"), args.output, args.full)
