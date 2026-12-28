"""Compare Cycles native shift, a new seed, and reconstructed wide plates."""

import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np

from . import cards, measure, plate


def _samples(directory, manifest):
    """Read only the fixed script outputs. Never resolve a path from metadata."""
    spec = json.loads(manifest)
    script = plate.digest(Path(cards.__file__).read_bytes())
    if not (
        spec["script_sha256"] == script
        and spec["device"] == "CPU"
        and spec["threads"] == 2
        and spec["samples"] == cards.SAMPLES
        and spec["seeds"] == cards.SEEDS
        and spec["lens_mm"] == 45
        and spec["sensor_width_mm"] == 36
        and spec["wide_sensor_width_mm"] == 45
        and math.isfinite(spec["seconds"])
        and spec["seconds"] > 0
    ):
        raise ValueError("wrong renderer or script")
    for q, shot in zip(cards.shots(), spec["frames"], strict=True):
        if not q.items() <= shot.items() or not 0 <= shot["projection_max_px"] < 0.001:
            raise ValueError("wrong shot")
        images = {}
        for key in cards.SEEDS:
            name = f"{q['id']}_{key}.exr"
            if shot[key] != name:
                raise ValueError("wrong filename")
            image = plate.read(directory / name, shot["sha256"][key])
            dims = (
                (cards.WIDE_HEIGHT, cards.WIDE_WIDTH)
                if key == "wide"
                else (cards.HEIGHT, cards.WIDTH)
            )
            if (
                image.shape != dims + (4,)
                or np.max(abs(image[:, :, :3].sum(axis=2) - 4 * image[:, :, 3])) > 1e-5
            ):
                raise ValueError("wrong plate")
            images[key] = image
        yield q, images


def run(engine, folder, expected):
    directory = Path(folder)
    manifest = plate.pinned(directory / "manifest.json", expected, 65536)
    spec = json.loads(manifest)
    start = perf_counter()
    inputs = list(_samples(directory, manifest))
    timing = {"decode_validate_18": round(perf_counter() - start, 5), "encode_decode_12": 0.0}
    groups = {}
    corrected = 0
    maximum = 0.0
    for key in ("BOX", "BLACKMAN_HARRIS"):
        repeats = measure.Series()
        seq = []
        for q, images in inputs:
            if q["filter"] != key:
                continue
            f, x, y = q["frame"], q["left"], q["top"]
            source, ref = images["wide"], images["native"]
            repeats.add(f, images["repeat"], ref, whole=False)
            seq.append((f, source, ref, x, y))
            for mode in ("continuous", "sharp"):
                img = engine.crop(source, x, y, q["width"], q["height"], mode)
                guarded = img.copy()
                start = perf_counter()
                corrected += plate.rounding(guarded)
                plate.encode(guarded)  # also decodes and checks exact equality
                timing["encode_decode_12"] += perf_counter() - start
                maximum = max(maximum, float(abs(img - guarded).max()))
        result = measure.trial(engine, seq, whole=False)
        result["seed_difference"] = repeats.report()
        groups[key] = result
    timing["encode_decode_12"] = round(timing["encode_decode_12"], 5)
    return {
        "cases": groups,
        "projection_max_px": max(t["projection_max_px"] for t in spec["frames"]),
        "exposures": len(inputs) * 3,
        "samples": spec["samples"],
        "blender": spec["blender"],
        "render_seconds": spec["seconds"],
        "threads": spec["threads"],
        "file_seconds": timing,
        "rounded_pixels": corrected,
        "max_change_export": maximum,
        "guard_ratio_area": (cards.WIDE_HEIGHT * cards.WIDE_WIDTH) / (cards.HEIGHT * cards.WIDTH),
    }
