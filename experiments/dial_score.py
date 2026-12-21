"""Read-only Meridian repair audit. Call score() on a completed, stationary run."""

import json
import math
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time

from PIL import ImageFile

from experiments import take_metrics
from experiments.meridian_run import summarize

_FRAMES = range(1, 97)
_BLOCK_FLOOR = 0.92
_SIZE = (640, 360)
_PAIRS = (("s37", "s193"), ("s811", "s37"), ("s811", "s193"))
_PATCH = {
    "animated_seed": False,
    "adaptive": False,
    "backend": "METAL",
    "engine": "CYCLES",
    "compute": "GPU",
    "denoiser": "OPENIMAGEDENOISE",
    "size": list(_SIZE),
    "percentage": 100,
    "view_transform": "AgX",
    "look": "AgX - Medium High Contrast",
}


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or linked {path.name}")
    data = json.loads(path.read_bytes())
    if not data or not isinstance(data, dict):
        raise ValueError(f"Invalid {path.name}")
    return data


def _check(data, expected):
    for key, value in expected.items():
        if type(data.get(key)) is not type(value) or data[key] != value:
            raise ValueError(f"Inconsistent {key}")


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _timeline(times, frames, wall):
    if not _positive(wall) or not isinstance(times, list) or len(times) != len(frames):
        raise ValueError("Invalid process wall time or write count")
    previous = 0
    for frame, entry in zip(frames, times, strict=True):
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or type(entry[0]) is not int
            or entry[0] != frame
            or not _positive(entry[1])
            or not previous < entry[1] <= wall
        ):
            raise ValueError(f"Invalid write at frame {frame}")
        previous = entry[1]


def _digest(hashes):
    # Same order and binary concatenation as meridian_run.frame_digest.
    return sha256(b"".join(bytes.fromhex(h) for h in hashes)).hexdigest()


def _verify(folder, seed, frames, project_hash, provenance, *, patch=False):
    if folder.is_symlink():
        raise ValueError("Linked render directory")
    receipt = _read(folder / "receipt.json")
    if not provenance:
        device, blender = receipt.get("device"), receipt.get("blender")
        if (
            not isinstance(device, list)
            or not device
            or not all(isinstance(x, str) and x.strip() for x in [blender, *device])
        ):
            raise ValueError("Invalid Blender or device provenance")
        provenance.update(blender=blender, device=device)
    expected = {
        "seed": seed,
        "samples": 768 if patch else 192,
        "moving": True,
        "gpu_denoise_requested": True,
        **provenance,
        **(_PATCH if patch else {"height": 360, "probe": False}),
    }
    _check(receipt, {**expected, "project_sha256": project_hash, "frame_count": len(frames)})
    wall = receipt.get("process_wall_s")
    render = folder / "render.json"
    if patch:
        _timeline(receipt.get("times"), frames, wall)
        if render.exists():
            _check(
                _read(render),
                {**expected, "project_sha256": project_hash, "times": receipt["times"]},
            )
    else:
        meta = _read(render)
        _check(meta, expected)
        _timeline(meta.get("times"), frames, wall)
        _check(receipt, summarize(meta, wall))
        if not _positive(receipt.get("cpu_s")) or not _positive(receipt.get("peak_rss_bytes")):
            raise ValueError("Invalid original resource measurements")

    names = [f"frame_{i:04d}.png" for i in frames]
    if {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"} != set(names):
        raise ValueError("Unexpected PNG timeline")
    hashes = {}
    byte_count = 0
    for name in names:
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Invalid {name}")
        data = path.read_bytes()
        hashes[name] = sha256(data).hexdigest()
        byte_count += len(data)
    digest = _digest(hashes.values())
    if patch:
        _check(receipt, {"frame_sha256": hashes})
    else:
        _check(receipt, {"frames_digest": digest, "frame_bytes": byte_count})
    return {
        "seed": seed,
        "samples": expected["samples"],
        "frame_count": len(frames),
        "process_wall_s": wall,
        "frame_bytes": byte_count,
        "frames_digest": digest,
        "frame_sha256": hashes,
    }


def _targets(rows):
    below = [r["frame"] for r in rows if r["min_block_ssim"] < _BLOCK_FLOOR]
    targets = {i + d for i in below for d in (-1, 0, 1) if i + d in _FRAMES}
    return below, sorted(targets)


def _failed(row):
    limits = take_metrics._LIMITS
    return (
        min(row["ssim"], row["min_block_ssim"]) < limits["min_ssim"]
        or row["luma_mae"] > limits["max_luma_mae"]
        or row["rgb_mae"] > limits["max_rgb_mae"]
        or row["max_tile_mae"] > limits["max_tile_mae"]
        or (row["temporal_mae"] is not None and row["temporal_mae"] > limits["max_temporal_mae"])
    )


def _compare(root, originals, repairs):
    """Decode each seed once per frame. Each pair carries its own previous residual."""
    start = perf_counter()
    rows = {pair: [] for pair in _PAIRS}
    previous = dict.fromkeys(_PAIRS)
    digests = {}
    # The moving take and fresh repairs should never reuse a byte-identical PNG.
    seen = set()
    for render in (*originals.values(), *repairs.values()):
        for digest in render["frame_sha256"].values():
            if digest in seen:
                raise ValueError("Repeated PNG in moving renders")
            seen.add(digest)

    for seed, record in originals.items():
        hashes = record["frame_sha256"].copy()
        if seed in repairs:
            hashes.update(repairs[seed]["frame_sha256"])
        digests[seed] = _digest(hashes.values())

    for frame in _FRAMES:
        name = f"frame_{frame:04d}.png"
        images = {}
        for seed in originals:
            patched = seed in repairs and name in repairs[seed]["frame_sha256"]
            folder = root / "patch" if patched else root
            images[seed] = take_metrics._read(folder / seed / name, _SIZE)
        for pair in _PAIRS:
            a, b = pair
            row, previous[pair] = take_metrics._measure(frame, images[a], images[b], previous[pair])
            rows[pair].append(row)

    comparisons = {}
    for (a, b), metrics in rows.items():
        result = take_metrics._summary(metrics, _SIZE)
        result["failed_frames"] = [r["frame"] for r in metrics if _failed(r)]
        result["frame_metrics_sha256"] = sha256(
            json.dumps(metrics, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
        result["reference_digest"] = digests[a]
        result["candidate_digest"] = digests[b]
        comparisons[f"{a}_vs_{b}"] = result
    base = originals["s37"]["process_wall_s"] + originals["s193"]["process_wall_s"]
    control = originals["s811"]["process_wall_s"]
    extra = sum(r["process_wall_s"] for r in repairs.values())
    return {
        "comparisons": comparisons,
        "whole_take_passed": all(r["protocol_passed"] for r in comparisons.values()),
        "reference_process_wall_s": base + extra,
        "control_process_wall_s": control,
        "repair_process_wall_s": extra,
        "process_wall_s": base + control + extra,
        "comparison_wall_s": perf_counter() - start,
    }


def score(root: Path, project: Path) -> dict:
    """Verify both arms or raise on invalid evidence. No render, copy or report writes.

    Arm process totals include the shared s811 control. Count each render just once
    in total_process_wall_s. Audit timings cover this invocation only.
    """
    start, cpu = perf_counter(), process_time()
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("Disable truncated image loading")
    project_hash = sha256(project.read_bytes()).hexdigest()
    provenance = {}
    originals = {
        f"s{seed}": _verify(root / f"s{seed}", seed, _FRAMES, project_hash, provenance)
        for seed in (37, 193, 811)
    }
    unchanged = _compare(root, originals, {})
    below, targets = _targets(unchanged["comparisons"]["s37_vs_s193"]["frame_metrics"])
    repairs = {}
    if (root / "patch").is_symlink():
        raise ValueError("Linked patch directory")
    for seed in (37, 193):
        folder = root / "patch" / f"s{seed}"
        if targets:
            repairs[f"s{seed}"] = _verify(
                folder, seed, targets, project_hash, provenance, patch=True
            )
        elif folder.exists():
            raise ValueError("Unexpected repair without targets")
    patched = _compare(root, originals, repairs)
    return {
        "scope": "Development seed agreement only. All three complete pairs must pass per arm. "
        "Partial improvements do not qualify. Independent visual and motion review required.",
        "project_sha256": project_hash,
        "originals": originals,
        "repairs": repairs,
        "block_floor": _BLOCK_FLOOR,
        "below_floor_frames": below,
        "target_frames": targets,
        "unchanged": unchanged,
        "patched": patched,
        "total_process_wall_s": patched["process_wall_s"],
        "audit_wall_s": perf_counter() - start,
        "audit_cpu_s": process_time() - cpu,
    }
