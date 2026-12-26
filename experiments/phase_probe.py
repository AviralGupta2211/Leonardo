"""Check proposed four-spp draws with the unchanged #177 Metal probe in two batches."""

import argparse
import json
import os
import struct
import subprocess
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from . import phase_shader
from . import strata_probe as base
from .lathe_schema import require

BATCHES = (
    ("original", "joint", "separated", "pixel"),
    ("original", "joint", "separated", "quarter"),
)
# Raw little-endian float2 streams in #177 case order. Both controls match the
# recorded device result. The CPU test model reproduces all five pins.
EXPECTED = {
    "original": "971492cd6eb6c12fcb0e71672b897aa7f27f75e108c9260e4f59c24778095f0f",
    "joint": base.EXPECTED_JOINT,
    "separated": "b9139a51ffd0e0e835b8823716adbe0cdf17042a66323f46552072abf65c8509",
    "pixel": "748741afdb9a69d77c9ac955f79324192b6331f5b61bc7807260ea972fab5888",
    "quarter": "f4368d3e518b7b2dba371347584c51acf8b39f12cbcc473f425deca0d6fc9155",
}
GROUPS = {
    "joint": (1, base.TILE_PARTITIONS),
    "separated": (2, base.TILE_PARTITIONS),
    "quarter": (1, ((4, 4),)),
}


def _blocks(streams, case):
    size = case[0] * case[1] * 32
    blocks = {}
    for stream, batch in zip(streams, BATCHES, strict=True):
        require(stream.read(base.SPEC.size) == base.SPEC.pack(*case), "Missing or misordered grid")
        for policy in batch:
            raw = stream.read(size)
            require(len(raw) == size, "Truncated sample buffer")
            require(blocks.setdefault(policy, raw) == raw, f"Different {policy} across batches")
    return blocks


def _groups(points, width, step):
    # Clear bit 0 for neighbors, or bit 1 for equal parities in each 4x4 footprint.
    groups = {}
    for i in range(0, len(points), 4):
        y, x = divmod(i // 4, width)
        groups.setdefault((x & ~step, y & ~step), []).extend(points[i : i + 4])
    return groups.values()


def _coverage(policy, points, width, counts):
    if policy != "original":
        for i in range(0, len(points), 4):
            base._occupancy(points[i : i + 4], base.PIXEL_PARTITIONS, policy)
    if policy in GROUPS:
        step, partitions = GROUPS[policy]
        for group in _groups(points, width, step):
            base._occupancy(group, partitions, policy)
            counts["full_groups" if len(group) == 16 else "edge_groups"] += 1
    # Observe the same adjacent footprint for every policy, without requiring
    # spatial constraints that the pixel and separated samplers do not impose.
    for tile in _groups(points, width, 1):
        if len(tile) == 16:
            counts["adjacent_tiles"] += 1
            counts["adjacent_4x4"] += len({(int(x * 4), int(y * 4)) for x, y in tile}) == 16
            counts["adjacent_sixteenths"] += all(
                len({int(p[axis] * 16) for p in tile}) == 16 for axis in (0, 1)
            )


def validate(first: bytes, second: bytes) -> dict:
    streams = BytesIO(first), BytesIO(second)
    hashes = {p: sha256() for p in phase_shader.POLICIES}
    counts = {p: {"adjacent_tiles": 0, "adjacent_4x4": 0, "adjacent_sixteenths": 0} for p in hashes}
    for p, (step, parts) in GROUPS.items():
        counts[p].update(
            step=step, partitions=[f"{x}x{y}" for x, y in parts], full_groups=0, edge_groups=0
        )
    for case in base.CASES:
        quarters = {}
        for policy, raw in _blocks(streams, case).items():
            hashes[policy].update(raw)
            points = list(struct.iter_unpack("<2f", raw))
            coords = [v for xy in points for v in xy]
            require(all(0 <= v < 1 for v in coords), f"Nonfinite or out-of-range {policy} sample")
            if policy != "original":
                on_grid = all((v * base.Q24).is_integer() for v in coords)
                require(on_grid, f"Off-grid {policy} sample")
            _coverage(policy, points, case[0], counts[policy])
            if policy in ("joint", "quarter"):
                quarters[policy] = [(int(x * 4), int(y * 4)) for x, y in points]
        require(quarters["quarter"] == quarters["joint"], "Changed joint quarter assignment")
    require(not any(s.read(1) for s in streams), "Trailing probe data")
    pins = {p: h.hexdigest() for p, h in hashes.items()}
    for p, value in pins.items():
        require(value == EXPECTED[p], f"Unexpected {p} sample digest")
    return {
        "schema": "phase-probe/1",
        "grids": [list(g) for g in base.GRIDS],
        "seeds": list(base.SEEDS),
        "dimensions": list(base.DIMENSIONS),
        "samples_per_pixel": 4,
        "batches": [list(b) for b in BATCHES],
        "dispatches": len(base.CASES) * sum(map(len, BATCHES)),
        "pairs_per_policy": sum(w * h * 4 for w, h, _, _ in base.CASES),
        "pixel_partitions_except_original": [f"{x}x{y}" for x, y in base.PIXEL_PARTITIONS],
        "coverage": counts,
        "joint_quarters_preserved": True,
        "independence_tested": False,
        "pairs_sha256": pins,
    }


def run(fusion: Path, destination: Path) -> dict:
    require(fusion.is_file() and fusion.stat().st_size <= 512 * 1024, "Invalid Fusion input")
    source = fusion.read_bytes()
    programs = {p: phase_shader.diagnostic(source, p) for p in phase_shader.POLICIES}
    destination.mkdir(mode=0o700)
    with TemporaryDirectory(dir=destination) as tmp:
        scratch = Path(tmp).resolve()
        worker = scratch / "probe"
        base.compile_worker(worker)
        paths = {p: scratch / f"{p}.metal" for p in programs}
        for p, path in paths.items():
            path.write_bytes(programs[p])
        specs = b"".join(base.SPEC.pack(*case) for case in base.CASES)
        request = struct.pack("<I", len(base.CASES)) + specs
        outputs = []
        for batch in BATCHES:
            result = subprocess.run(
                [worker, *(paths[p] for p in batch)],
                input=request,
                stdout=subprocess.PIPE,
                check=True,
                timeout=90,
            )
            outputs.append(result.stdout)
        report = validate(*outputs)
        report["fusion_sha256"] = sha256(source).hexdigest()
        report["diagnostic_sha256"] = {p: sha256(s).hexdigest() for p, s in programs.items()}
        staged = scratch / "report.json"
        staged.write_text(json.dumps(report, sort_keys=True, allow_nan=False) + "\n", "utf-8")
        os.link(staged, destination / staged.name)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fusion", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.fusion, args.destination), sort_keys=True))
