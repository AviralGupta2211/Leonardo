"""Export integer luma sums for independent SSIM replay without sharing Blender metadata."""

import argparse
import json
import math
from pathlib import Path

from .lathe_record import read
from .lathe_schema import require
from .reference_iv import BLOCK, LIMITS, SIZE, pinned


def moments(a, b):
    """Raster order. Each record is (n, sum x, sum y, sum x², sum y², sum xy)."""
    require(a.size == b.size, "Unmatched dimensions")
    a, b = a.convert("L"), b.convert("L")
    for y in range(0, a.height, BLOCK):
        for x in range(0, a.width, BLOCK):
            box = x, y, min(x + BLOCK, a.width), min(y + BLOCK, a.height)
            aa, bb = (img.crop(box).tobytes() for img in (a, b))
            yield [
                len(aa),
                sum(aa),
                sum(bb),
                sum(i * i for i in aa),
                sum(i * i for i in bb),
                sum(i * j for i, j in zip(aa, bb, strict=True)),
            ]


def score(row):
    """Population covariance form. Keep squared sums in integers until the final ratio."""
    require(len(row) == 6 and all(type(v) is int and v >= 0 for v in row), "Invalid moment")
    n, a, b, aa, bb, ab = row
    u, v, c = n * aa - a * a, n * bb - b * b, n * ab - a * b
    require(
        0 < n <= BLOCK**2
        and max(a, b) <= n * 255
        and aa <= 255 * a
        and bb <= 255 * b
        and u >= 0
        and v >= 0
        and c * c <= u * v,
        "Impossible moments",
    )
    first = (255 * n * 0.01) ** 2
    second = (255 * n * 0.03) ** 2
    return (2 * a * b + first) / (a * a + b * b + first) * ((2 * c + second) / (u + v + second))


def validate(document, report):
    selection = [r for r in report["runs"] if r["samples"] == 1024 and r["shot"] == "edit"]
    links = {r["seed"]: r["writes"][0]["sha256"] for r in selection}
    require(
        document["schema"] == "reference-witness/1"
        and document["size"] == list(SIZE)
        and document["sha256"] == [links[8069], links[10037]]
        and len(selection) == 2,
        "Wrong reference pair",
    )
    (pose,) = (p for p in report["poses"] if p["shot"] == "edit" and p["frame"] == 96)
    pair = pose["within"]["1024"]
    rows = document["moments"]
    cols = math.ceil(SIZE[0] / BLOCK)
    count = cols * math.ceil(SIZE[1] / BLOCK)
    require(
        len(rows) == count
        and all(
            row[0]
            == min(BLOCK, SIZE[0] - (i % cols) * BLOCK) * min(BLOCK, SIZE[1] - (i // cols) * BLOCK)
            for i, row in enumerate(rows)
        ),
        "Wrong grid",
    )
    scores = list(map(score, rows))
    require(
        [i for i, s in enumerate(scores) if s < LIMITS["min_block_ssim"]]
        == pair["disagreement_indices"]
        and math.isclose(min(scores), pair["min_block_ssim"], rel_tol=0, abs_tol=1e-12)
        and math.isclose(sum(scores) / count, pair["ssim"], rel_tol=0, abs_tol=1e-12),
        "Independent score mismatch",
    )
    return scores


def export(parent, report):
    hashes, images = [], []
    for seed in (8069, 10037):
        (row,) = (
            r
            for r in report["runs"]
            if r["samples"] == 1024 and r["shot"] == "edit" and r["seed"] == seed
        )
        hashes.append(row["writes"][0]["sha256"])
        path = parent / f"1024-{seed}-edit" / "frame_0096.png"
        images.append(pinned(path, hashes[-1], size=SIZE))
    result = {
        "schema": "reference-witness/1",
        "size": list(SIZE),
        "sha256": hashes,
        "moments": list(moments(*images)),
    }
    validate(result, report)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "report", "dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    doc = export(args.parent, read(args.report))
    with args.dest.open("x") as f:
        json.dump(doc, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")
