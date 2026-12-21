"""Select repair regions from candidate images. Test labels are read only during scoring."""

import argparse
from pathlib import Path
from time import perf_counter

from PIL import Image

from .halo_run import digest, write
from .lathe_record import read
from .lathe_schema import require
from .rescue_metric import mask, scores
from .rescue_model import features, predict, train
from .rescue_rect import select

TRAIN = list(range(1, 97, 12))
PROBES = [6, 24, 48, 72, 96]
SIZE = (1920, 1080)
BUDGET = 0.15
FLOOR = 0.92


def receipt(folder):
    r = read(folder / "result.json")
    require(
        r["frames"] == list(range(1, 97))
        and [w["frame"] for w in r["writes"]] == r["frames"]
        and tuple(r["size"]) == SIZE,
        "Expected a full 1080p sequence",
    )
    return r


def pixels(folder, r, f):
    path = folder / f"frame_{f:04d}.png"
    require(r["writes"][f - 1]["sha256"] == digest(path), "Changed input")
    with Image.open(path) as im:
        require(im.size == SIZE and im.mode == "RGB", "Invalid frame")
        return im.copy()


def calibrate(candidate, control):
    start = perf_counter()
    a, b = receipt(candidate), receipt(control)
    require(a["scene_sha256"] == b["scene_sha256"], "Different scene")
    X, y = [], []
    for f in TRAIN:
        im = pixels(candidate, a, f)
        X.extend(features(im))
        y.extend(value < FLOOR for value in scores(pixels(control, b, f), im))
    model = train(X, y)
    return {
        "frames": TRAIN,
        "scene": a["scene_sha256"],
        "train_inputs": [[r["writes"][f - 1]["sha256"] for r in (a, b)] for f in TRAIN],
        "examples": len(y),
        "bad": sum(y),
        "model": model,
        "wall_s": perf_counter() - start,
    }


def area(rects):
    return sum((u - x) * (v - y) for x, y, u, v in rects)


def padded(rects, halo):
    w, h = SIZE
    return [
        [max(x - halo, 0), max(y - halo, 0), min(u + halo, w), min(v + halo, h)]
        for x, y, u, v in rects
    ]


def plan(candidate, model_file, regions=3):
    require(regions in (1, 3), "Unknown crop count")
    start = perf_counter()
    record = receipt(candidate)
    training = read(model_file)
    require(training["frames"] == TRAIN, "Unexpected training schedule")
    rows = []
    subset = [f for f in record["frames"] if f not in TRAIN]
    for f in subset:
        tick = perf_counter()
        values = features(pixels(candidate, record, f))
        prediction = predict(training["model"], values)
        rects = select(prediction, *SIZE, BUDGET, regions)
        require(
            len(prediction) == 8160 and area(rects) <= BUDGET * SIZE[0] * SIZE[1],
            "Invalid selection",
        )
        rows.append(
            {
                "frame": f,
                "rects": rects,
                "seconds": perf_counter() - tick,
                "fraction": area(rects) / (SIZE[0] * SIZE[1]),
            }
        )
    return {
        "model": digest(model_file),
        "source": digest(candidate / "result.json"),
        "budget": BUDGET,
        "rows": rows,
        "wall_s": perf_counter() - start,
    }


def confusion(actual, rects):
    bad = [v < FLOOR for v in actual]
    selected = mask(SIZE, rects)
    tp = sum(a and b for a, b in zip(bad, selected, strict=True))
    return {
        "bad": sum(bad),
        "chosen": sum(selected),
        "caught": tp,
        "worst_outside": min(
            (v for v, p in zip(actual, selected, strict=True) if not p), default=1
        ),
    }


def evaluate(candidate, control, plan_file):
    start = perf_counter()
    p = read(plan_file)
    a, b = receipt(candidate), receipt(control)
    require(
        a["scene_sha256"] == b["scene_sha256"] and p["source"] == digest(candidate / "result.json"),
        "Plan/scene mismatch",
    )
    require(
        [r["frame"] for r in p["rows"]] == [i for i in range(1, 97) if i not in TRAIN],
        "Changed split",
    )
    rows = []
    for row in p["rows"]:
        f = row["frame"]
        actual = scores(pixels(control, b, f), pixels(candidate, a, f))
        rows.append({"frame": f, "worst": min(actual), **confusion(actual, row["rects"])})
    bad, chosen, caught = [sum(r[k] for r in rows) for k in ("bad", "chosen", "caught")]
    return {
        "plan": digest(plan_file),
        "control": digest(control / "result.json"),
        "bad": bad,
        "chosen": chosen,
        "caught": caught,
        "tested": len(rows) * 8160,
        "recall": caught / max(1, bad),
        "precision": caught / max(1, chosen),
        "optimistic_passes": sum(r["worst_outside"] >= FLOOR for r in rows),
        "rows": rows,
        "wall_s": perf_counter() - start,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("--single", type=Path, help="Reuse the specified trained model for one crop")
    a = p.parse_args()
    root = a.work
    root.mkdir(parents=True, exist_ok=True)
    model = root / "model.json"
    if a.single:
        with model.open("xb") as stream:
            stream.write(a.single.read_bytes())
    else:
        write(
            model, calibrate(a.original / "movieNightshift", a.original / "conventionalNightshift")
        )
    for name in ("Nightshift", "Satsuma"):
        write(
            root / (name + "-plan.json"),
            plan(a.original / ("movie" + name), model, 1 if a.single else 3),
        )
    for name in ("Nightshift", "Satsuma"):
        report = evaluate(
            a.original / ("movie" + name),
            a.original / ("conventional" + name),
            root / (name + "-plan.json"),
        )
        write(root / (name + "-quality.json"), report)
        print(
            name,
            {k: v for k, v in report.items() if k not in ("rows", "control", "plan")},
            flush=True,
        )
