"""Audit a Solstice animation, saved project, sampled images and measurement records."""

import hashlib
import json
import sys
from pathlib import Path

from leonardo.evaluation import inspect_render


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def audit(search, final):
    def read(folder, name):
        return json.loads((folder / f"{name}.json").read_text())

    render = read(final, "render")
    verify = read(final, "verify")
    mask = read(final, "mask")
    cache = read(final, "benchmark")
    plan = read(search, "report")["animation"]
    integrity = inspect_render(
        final, 96, size=tuple(render["resolution"]), blend_name="solstice.blend"
    )
    if not (
        integrity.passed
        and verify["passed"]
        and mask["passed"]
        and cache["passed"]
        and render["frames"] == list(range(1, 97))
        and verify["frames_checked"] == 96
        and mask["frames_checked"] == cache["frames"] == 96
        and verify["transform_keyframes"] == plan["sparse_transform_keys"]
        and cache["dense_sha256"] == cache["cached_sha256"]
    ):
        raise ValueError("Failed integrity or inconsistent experiment records")
    hashes = [digest(f) for f in sorted((final / "frames").glob("frame_*.png"))]
    return {
        "frame_count": integrity.frame_count,
        "distinct_pngs": len(set(hashes)),
        "png_sequence_sha256": hashlib.sha256("".join(hashes).encode()).hexdigest(),
        "samples": {f"frame_{k:04d}.png": hashes[k - 1] for k in (1, 49)},
        "project_sha256": digest(final / "solstice.blend"),
        "movie_sha256": digest(final / "solstice.mp4"),
        "animation_sha256": digest(search / "animation.json"),
        "recipe_sha256": digest(search / "recipe.json"),
        "reports": {
            name: digest(final / f"{name}.json")
            for name in ("render", "verify", "mask", "benchmark")
        },
    }


if __name__ == "__main__":
    inputs, output = map(Path, sys.argv[1:])
    record = audit(inputs, output)
    with (output / "audit.json").open("x") as report:
        json.dump(record, report, indent=2, allow_nan=False)
        report.write("\n")
