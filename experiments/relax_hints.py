"""Ask local models for search priors using only public calibration samples."""

import argparse
import json
import tempfile
import time
from pathlib import Path

from . import motion_deepseek as deep
from . import motion_trial as trial
from .relaxation_check import calibration


def consult(models):
    from PIL import Image, ImageDraw

    xs, ys = calibration()
    sample = ", ".join(f"({x:.3g}, {y:.4g})" for x, y in zip(xs[::4], ys[::4], strict=True))
    options = ["A", "B", "C"]
    plot = Image.new("RGB", (616, 392), "white")
    ink = ImageDraw.Draw(plot)
    ink.line([(36, 25), (36, 355), (591, 355)], fill="black", width=2)
    ink.line(
        [(36 + 137 * x, 355 - 320 * y) for x, y in zip(xs, ys, strict=True)],
        fill="#165EAD",
        width=5,
    )
    first = (
        "Choose the basis to approximate remaining indentation during release, "
        "with 1 divided by 1 plus positive terms. (time, depth): "
        + sample
        + ". A: prioritize powers of time. B: prioritize terms that saturate. C: mix both equally. "
        "Which will keep the largest absolute depth error smallest?"
    )
    second = (
        "The blue curve is residual indentation over time. A steep region may need more "
        "weight for fitting. Should the search emphasize A: early time, B: late time, "
        "or C: use uniform weight for the whole curve?"
    )
    out = {}
    with trial.lease(models / "DeepSeek"):
        t = time.perf_counter()
        deep.verify(models / "DeepSeek")
        answer = deep.complete(models / "DeepSeek", first, options)
        if not answer["metal_reported"]:
            raise ValueError("No Metal offload")
        out["deepseek"] = {
            "choice": answer["response"],
            "wall_s": time.perf_counter() - t,
            "input": trial.digest([first, options]),
            "weights": deep.MODEL_SHA,
        }
    with tempfile.TemporaryDirectory() as scratch, trial.lease(models / "Kimi"):
        image = Path(scratch) / "curve.png"
        plot.save(image)
        row = {"id": "weight", "image": str(image), "options": options, "prompt": second}
        t = time.perf_counter()
        trial.verify_kimi(models / "Kimi")
        answers = trial.kimi_batch(models / "Kimi", [row], t + 240)
        trial.backend("kimi", "Metal", answers)
        if (
            len(answers) != 1
            or answers[0]["response"] not in options
            or answers[0]["id"] != "weight"
        ):
            raise ValueError("Unexpected prior")
        out["kimi"] = {
            "choice": answers[0]["response"],
            "wall_s": time.perf_counter() - t,
            "input": trial.signature(row),
            "weights": trial.KIMI_WEIGHTS,
            "mlx_peak_GiB": answers[0]["usage"]["mlx_peak_GiB"],
        }
    out["calibration"] = trial.digest([xs, ys])
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    data = consult(args.models.resolve())
    trial.write(args.destination, data)
    print(
        json.dumps({k: (v["choice"], v["wall_s"]) for k, v in data.items() if isinstance(v, dict)})
    )
