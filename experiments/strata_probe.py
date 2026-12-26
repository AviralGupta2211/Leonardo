"""Run with python -m experiments.strata_probe FUSION NEW_DIRECTORY on Apple Silicon."""

import argparse
import json
import os
import struct
import subprocess
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from . import strata_shader
from .lathe_schema import require

GRIDS = ((2, 2), (16, 8), (17, 11), (18, 12))
PIXEL_PARTITIONS = ((1, 4), (2, 2), (4, 1))
TILE_PARTITIONS = ((1, 16), (2, 8), (4, 4), (8, 2), (16, 1))
SEEDS = (0, 37, 271, 0xFFFFFFFF)
DIMENSIONS = tuple(range(32))
CASES = tuple((w, h, s, d) for (w, h), s, d in product(GRIDS, SEEDS, DIMENSIONS))
POLICIES = ("original", "camera", "light", "joint")
SPEC = struct.Struct("<4I")
Q24 = 1 << 24
WORKER = Path(__file__).with_suffix(".mm")
# CPU reference in test_strata_shader._sample, packed <2f after division by 2**24,
# in CASES, row, column, sample order. Also detects wrong seeds, pitch or jitter.
EXPECTED_JOINT = "4ab2ee03cf532ddc46c65dd82f3fd29aec28af75e1fbaa9d31d947d73e2fd3a1"


def _occupancy(points, partitions, label):
    for nx, ny in partitions:
        cells = {(int(x * nx), int(y * ny)) for x, y in points}
        require(len(cells) == len(points), f"{label} collision in {nx}x{ny}")


def _tiles(points, w, h):
    full = edge = 0
    for top in range(0, h, 2):
        for left in range(0, w, 2):
            tile = []
            for y in range(top, min(top + 2, h)):
                for x in range(left, min(left + 2, w)):
                    start = 4 * (w * y + x)
                    pixel = points[start : start + 4]
                    _occupancy(pixel, PIXEL_PARTITIONS, "Pixel")
                    tile.extend(pixel)
            # Clipped tiles must remain collision-free in all five partitions.
            _occupancy(tile, TILE_PARTITIONS, "Tile")
            if len(tile) == 16:
                full += 1
            else:
                edge += 1
    return full, edge


def validate(data: bytes) -> dict:
    stream = BytesIO(data)
    hashes = {policy: sha256() for policy in POLICIES}
    pixels = full = edge = 0
    low, high = Q24, 0
    for w, h, seed, dim in CASES:
        spec = SPEC.pack(w, h, seed, dim)
        require(stream.read(SPEC.size) == spec, "Missing or misordered probe grid")
        size = w * h * 4 * 8
        blocks = [stream.read(size) for _ in POLICIES]
        require(len(blocks[-1]) == size, "Truncated sample buffer")
        for policy, block in zip(POLICIES, blocks, strict=True):
            hashes[policy].update(block)
        original, camera, light, joint = blocks
        fixed, changed = (light, camera) if dim == 0 else (camera, light)
        require(fixed == original, "Unchanged samples differ from original")
        require(changed == joint and joint != original, "Unexpected changed samples")
        # Byte equality extends these range checks to both single-policy buffers.
        require(all(0 <= v < 1 for (v,) in struct.iter_unpack("<f", original)), "Original range")
        points = list(struct.iter_unpack("<2f", joint))
        for point in points:
            for value in point:
                require(0 <= value < 1, "Nonfinite or out-of-range sample")
                q = value * Q24
                require(q.is_integer(), "Off-grid sample")
                low, high = min(low, int(q)), max(high, int(q))
        full_count, edge_count = _tiles(points, w, h)
        full += full_count
        edge += edge_count
        pixels += w * h
    require(not stream.read(1), "Trailing probe data")
    digests = {policy: digest.hexdigest() for policy, digest in hashes.items()}
    require(digests["joint"] == EXPECTED_JOINT, "Joint samples differ from CPU reference")
    return {
        "schema": "strata-probe/1",
        "grids": [list(grid) for grid in GRIDS],
        "seeds": list(SEEDS),
        "dimensions": list(DIMENSIONS),
        "samples_per_pixel": 4,
        "dispatches": len(CASES) * len(POLICIES),
        "pairs_per_policy": pixels * 4,
        "pixels": pixels,
        "full_tiles": full,
        "edge_tiles": edge,
        "pixel_partitions": [f"{x}x{y}" for x, y in PIXEL_PARTITIONS],
        "tile_partitions": [f"{x}x{y}" for x, y in TILE_PARTITIONS],
        "joint_min_max_q24": [low, high],
        "unchanged_exact": True,
        "changed_matches_joint": True,
        "joint_cpu_exact": True,
        "pairs_sha256": digests,
    }


def compile_worker(target: Path) -> None:
    subprocess.run(
        [
            "xcrun",
            "clang++",
            "-arch",
            "arm64",
            "-O3",
            "-std=c++17",
            "-fobjc-arc",
            "-mmacosx-version-min=13.0",
            WORKER,
            "-framework",
            "Metal",
            "-framework",
            "Foundation",
            "-o",
            target,
        ],
        check=True,
        timeout=60,
    )


def run(fusion: Path, destination: Path) -> dict:
    require(fusion.is_file() and fusion.stat().st_size <= 512 * 1024, "Invalid Fusion input")
    source = fusion.read_bytes()
    programs = {p: strata_shader.diagnostic(source, p) for p in POLICIES}
    destination.mkdir(mode=0o700)
    with TemporaryDirectory(dir=destination) as tmp:
        scratch = Path(tmp).resolve()
        worker = scratch / "probe"
        compile_worker(worker)
        shaders = []
        for policy, program in programs.items():
            path = scratch / f"{policy}.metal"
            path.write_bytes(program)
            shaders.append(path)
        batch = struct.pack("<I", len(CASES)) + b"".join(SPEC.pack(*case) for case in CASES)
        result = subprocess.run(
            [worker, *shaders], input=batch, stdout=subprocess.PIPE, check=True, timeout=90
        )
        report = validate(result.stdout)
        report["fusion_sha256"] = sha256(source).hexdigest()
        report["diagnostic_sha256"] = {p: sha256(s).hexdigest() for p, s in programs.items()}
        staged = scratch / "report.json"
        staged.write_text(json.dumps(report, sort_keys=True, allow_nan=False) + "\n", "utf-8")
        os.link(staged, destination / staged.name)  # Atomic publication without replacement.
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fusion", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.fusion, args.destination), sort_keys=True))
