"""Compare a compact conditional trace with all eight labeled histories, before denoising."""

import argparse
from pathlib import Path

from . import lobe_run
from .halo_run import digest, write
from .lathe_schema import require

PROBES = (("hero", "original", 360, "1,48,96"), ("fill", "edit", 1080, "1,48,58,69,96"))
ARMS = ("deep", "identity", "budget", *(f"word{i}" for i in range(8)))


def plan():
    for scene, shot, height, frames in PROBES:
        for arm in ARMS:
            tag = f"lobe-raw-{scene}-{arm}"
            yield (
                tag,
                {
                    "scene": scene,
                    "name": shot,
                    "selected": frames,
                    "height": height,
                    "capture": True,
                    "policy": arm if arm in ARMS[:3] else "word",
                    "word": 0 if arm in ARMS[:3] else int(arm[-1]),
                },
            )


def capture(parent, finish):
    for tag, _ in plan():
        require(not (parent / tag).exists() and not (parent / tag).is_symlink(), "Existing capture")
    for tag, settings in plan():
        lobe_run.run(parent, finish, tag, **settings)


def compare(original, identity, compact, words):
    import numpy as np

    require(
        len(words) == 8 and original.shape[0] == 2 and compact.shape == original.shape,
        "Missing history",
    )
    require(
        np.isfinite(original).all() and np.array_equal(original, identity),
        "Rewriting the response changed the untruncated estimator",
    )
    require(
        np.isfinite(compact).all() and np.array_equal(compact[1], original[1]),
        "Signed detail changed",
    )
    total = np.zeros_like(original[0], dtype=np.float64)
    for word in words:
        require(
            word.shape == compact.shape
            and np.isfinite(word).all()
            and np.array_equal(word[1], original[1]),
            "Invalid label trace",
        )
        total += word[0]
    ref = total / 8
    error = np.abs(compact[0] - ref)
    scaled = error / (1 + np.abs(ref))
    require(scaled.max() <= 32 * 2**-23, "Aggregate failed to recover all admissible histories")
    return {
        "max_abs": float(error.max()),
        "max_scaled": float(scaled.max()),
        "mean_abs": float(error.mean()),
        "changed_channels": int(np.count_nonzero(compact[0] != original[0])),
        "detail_identical": True,
        "channels": int(compact[0].size),
    }


def evaluate(parent, finish):
    import numpy as np

    runs = {tag: lobe_run.receipt(parent, finish, tag, **settings) for tag, settings in plan()}
    devices = {w["worker"]["device"] for r in runs.values() for w in r["writes"]}
    require(
        len(devices) == 1 and len({r["build"] for r in runs.values()}) == 1, "Different workers"
    )
    results = []
    for scene, shot, height, frames in PROBES:
        tags = [f"lobe-raw-{scene}-{arm}" for arm in ARMS]
        receipts = [runs[t] for t in tags]
        rows = []
        for i, frame in enumerate(receipts[0]["frames"], 1):
            a, b = (r["writes"][i - 1] for r in receipts[:2])
            require(
                a["sha256"] == b["sha256"] and a["raw_sha256"] == b["raw_sha256"],
                "Identity trace changed",
            )
            paths = [parent / t / f"probe-{i}.f32" for t in tags]
            arrays = [np.memmap(p, dtype="<f4", mode="r").reshape(2, -1) for p in paths]
            stats = compare(*arrays[:3], arrays[3:])
            require(stats["changed_channels"] > 0, "Vacuous control")
            rows.append({"frame": frame, **stats})
        results.append(
            {
                "scene": scene,
                "shot": shot,
                "height": height,
                "rows": rows,
                "project": receipts[0]["project"],
                "triangles": receipts[0]["triangles"],
                "checksums": {t: digest(parent / t / "result.json") for t in tags},
            }
        )
    return {
        "schema": "lobe-control/1",
        "identity_pixel_exact": True,
        "build": next(iter(runs.values()))["build"],
        "results": results,
        "speed_credit": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("parent", "finish", "dest"):
        p.add_argument(k, type=Path)
    p.add_argument("--capture", action="store_true")
    args = p.parse_args()
    require(not args.dest.exists(), "Existing report")
    if args.capture:
        capture(args.parent, args.finish)
    write(args.dest, evaluate(args.parent, args.finish))
