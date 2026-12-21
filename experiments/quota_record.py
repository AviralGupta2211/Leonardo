"""Equal primary-path trials on the two 1080p Forge development layouts.

Use the audited Relay and Witness replays. The predictor never sees the
reference images. The scoring step runs only after all candidates finish.
"""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace

from PIL import Image

from . import (
    quota_shader,
    relay_record,
    relay_run,
    relay_shader,
    take_metrics,
    witness_math,
    witness_runs,
)
from .alloy_control import frame_hash
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

SIZE = (1920, 1080)
BUDGETS = {
    "rapid": (2, 1, 4, "joint"),
    "middle": (4, 1, 4, "joint"),
    "fine": (8, 2, 3, "tangent"),
}
FRAMES = list(witness_runs.FRAMES)


def cases():
    for index, budget in enumerate(BUDGETS):
        for shot in witness_runs.SHOTS:
            variants = quota_shader.VARIANTS
            if (index % 2 == 1) ^ (shot == "edit"):
                variants = tuple(reversed(variants))
            for variant in variants:
                yield budget, shot, variant


def arguments(base, finish, dest, budget, name, variant):
    spp, mode, iterations, kernel = BUDGETS[budget]
    return SimpleNamespace(
        root=base,
        control_root=base,
        name=name,
        finish=finish,
        shader=dest / f"{kernel}-{variant}.metal",
        dest=dest / f"{budget}-{name}-{variant}",
        seed=37,
        samples=spp,
        mode=mode,
        height=1080,
        iterations=iterations,
        frames="1,48,96",
    )


def aligned(args, scene, code):
    frames = scene["frames"]
    require(
        [f["frame"] for f in frames] == list(range(1, 97))
        and all(abs(f["camera"][3] - 36 / (2 * 59)) < 1e-7 for f in frames),
        "Expected Relay 59 mm camera throughout",
    )
    control = args.control_root
    frozen = read(control / ("rapid" + args.name) / "result.json")
    matches(
        frozen,
        {
            "backend": "relay",
            "project": scene["project"],
            "triangles": scene["triangles"],
            "frames": list(range(1, 97)),
            "size": list(SIZE),
            "samples": 2,
            "mode": 1,
            "seed": 37,
            "iterations": 4,
        },
    )
    # Compare against the archived Relay control before accepting a new shader.
    # A replacement worker must separately record and verify its own build.
    matches(
        frozen["code"],
        {
            "scene.json": code["scene.json"],
            args.name + "-report.json": code[args.name + "-report.json"],
            "agx.png": code["agx.png"],
            "relay": digest(control / "relay"),
            "joint.metal": digest(control / "kernels/joint.metal"),
        },
    )


def verify(args):
    scene, code = relay_run.inputs(args.root, args.name, args.finish, args.shader)
    aligned(args, scene, code)
    folder = args.dest
    receipt = read(folder / "result.json")
    matches(
        receipt,
        {
            "backend": "relay",
            "code": code,
            "project": scene["project"],
            "triangles": scene["triangles"],
            "frames": FRAMES,
            "size": list(SIZE),
            "seed": 37,
            "iterations": args.iterations,
            "samples": args.samples,
            "mode": args.mode,
        },
    )
    relay_record.check_times(receipt)
    paths = [folder / f"frame_{i:04d}.png" for i in FRAMES]
    require(set(folder.glob("*.png")) == set(paths), "Unexpected PNG inventory")
    for row, path, i in zip(receipt["writes"], paths, FRAMES, strict=True):
        matches(row, {"frame": i, "sha256": frame_hash(path, SIZE)})
    return receipt


def pinned(path, expected, size=SIZE):
    """Decode exactly the PNG bytes checked by alloy_control or verify above."""
    require(path.is_file() and not path.is_symlink(), "Invalid probe path")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, "Changed probe")
    stream = BytesIO(data)
    with Image.open(stream, formats=["PNG"]) as image:
        require(
            image.size == size
            and image.mode == "RGB"
            and data[24:26] == b"\x08\x02"
            and not image.is_animated
            and "transparency" not in image.info,
            "Unexpected probe format",
        )
        image.verify()
    require(
        data.endswith(take_metrics._IEND) and stream.tell() in (len(data) - 4, len(data)),
        "Invalid PNG end chunk",
    )
    with Image.open(stream, formats=["PNG"]) as image:
        return image.copy()


def score(args, references, variant):
    receipt = verify(args)
    reports = []
    for frame, row in zip(FRAMES, receipt["writes"], strict=True):
        image = pinned(args.dest / f"frame_{frame:04d}.png", row["sha256"])
        a, b = references[args.name, frame]
        report = witness_math.measure(image, a, b)
        # Sparse probes cannot measure flicker.
        single, _ = take_metrics._measure(frame, a, image, None)
        reports.append(
            {
                "frame": frame,
                **report,
                "ssim_a": single["ssim"],
                "min_block_ssim_a": single["min_block_ssim"],
                "max_tile_mae_a": single["max_tile_mae"],
            }
        )
    return {
        "name": args.dest.name,
        "counts_per_frame": quota_shader.ray_counts(*SIZE, args.samples, args.mode, variant),
        "project": receipt["project"],
        "triangles": receipt["triangles"],
        "code": receipt["code"],
        "device": receipt["device"],
        "sha256": [w["sha256"] for w in receipt["writes"]],
        "worker_s": receipt["worker"]["wall_s"],
        "wall_s": receipt["wall_s"],
        "gpu_s": sum(w["worker"]["gpu_s"] for w in receipt["writes"]),
        "recurrent": sum(r["failures_both_with_agreement"] for r in reports),
        "signed_mse": fmean(r["signed_mse"] for r in reports),
        "mean_ssim_a": fmean(r["ssim_a"] for r in reports),
        "probes": reports,
    }


def references(base):
    records = witness_runs.verify(base)
    inputs = {}
    hashes = {}
    for name in witness_runs.SHOTS:
        for index, frame in enumerate(FRAMES):
            pair, expected = [], []
            for seed in (101, 211):
                run = f"seed{seed}{name}"
                row = records[run]["writes"][index]
                require(row["frame"] == frame, "Unexpected probe order")
                pair.append(pinned(base / run / f"frame_{frame:04d}.png", row["sha256"]))
                expected.append(row["sha256"])
            inputs[name, frame] = tuple(pair)
            hashes[f"{name}-{frame}"] = expected
    return inputs, hashes


def execute(base, alloy, finish, dest, render):
    if render:
        dest.mkdir()
    table = build(alloy)
    for kernel in sorted({b[-1] for b in BUDGETS.values()}):
        calibrated = relay_shader.source(table, kernel)
        for variant in quota_shader.VARIANTS:
            path = dest / f"{kernel}-{variant}.metal"
            body = quota_shader.source(calibrated, variant)
            if render:
                with path.open("xb") as f:
                    f.write(body)
            require(path.read_bytes() == body, "Unexpected shader")
    if render:
        for case in cases():
            relay_run.run(arguments(base, finish, dest, *case))
    controls, hashes = references(base)
    results = []
    for case in cases():
        args = arguments(base, finish, dest, *case)
        row = score(args, controls, case[-1])
        print(
            row["name"],
            row["recurrent"],
            round(row["signed_mse"] * 1e6, 2),
            round(row["gpu_s"], 4),
            flush=True,
        )
        results.append(row)
    require(len({r["device"] for r in results}) == 1, "Mixed devices")
    return {"settings": BUDGETS, "reference_sha256": hashes, "results": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "alloy", "finish", "dest", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--render", action="store_true")
    a = p.parse_args()
    write(a.output, execute(a.base, a.alloy, a.finish, a.dest, a.render))
