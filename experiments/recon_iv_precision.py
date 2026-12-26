"""Offline, exhaustive support-boundary diagnostic for the archived #170 raw panel.

Run python -m experiments.recon_iv_precision PARENT OUTPUT NEW_JSON on Python 3.11
with NumPy. PARENT contains the retained build and raw jobs, OUTPUT contains finish/.
Use one process. All three resolves call the original scalar oracle on aligned strips
with a one-cell halo. Reduction is shared once per pose after bitwise equality checks.
The captured low OIDN output is an input. No worker, image scoring or display replay.
"""

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import recon_iv_control as control
from . import recon_iv_filter as oracle
from .halo_run import digest
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "evidence/170-reconstruction/controlled.json"
CONTROL = "985c593763412191264b4bb6c02786ce978d0ebd5b055209fc4e071f38fb2714"
PINS = {
    "recon_iv_control.py": "87d989cda6bc3244d5cf5af752293fed874af441fe4128620d97746390b37176",
    "recon_iv_filter.py": "a22f536a654cf18ea0f4da0215c0b56974fab7a369ab453ab94858ae35e8280c",
    "recon_iv_filter.metal": "39c4dc1e5690c78cd20e094b87ad4c4be45d24acdff9321d9348522cdb778572",
}
ARMS = ("linear", "guided", "detail")
STAGES = ("reduce", *ARMS, "detail_boundary")
COUNTS = ("pixels", "channels", "above_pixels", "above_channels")
MAX_EXAMPLES = 16


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def _pinned(parent, output):
    """Rebuild the entire sparse report, including all 14 receipt and 80 array hashes."""
    require(digest(ARCHIVE) == CONTROL, "Changed archived control")
    require(all(digest(HERE / name) == pin for name, pin in PINS.items()), "Changed source")
    panel = control.verify(parent, output / "finish")
    require(sha256(_encode(panel).encode()).hexdigest() == CONTROL, "Unpinned raw panel")
    return panel


def _load(parent, pose, index):
    hashes = pose["array_sha256"]
    data = {}
    for arm in ARMS:
        expected = {"resolved": hashes["resolved"][arm]}
        if arm == "detail":
            expected.update({k: hashes[k] for k in ("film", "small", "low")})
        folder = parent / f"raw-{pose['scene']}-{arm}"
        arrays = control._arrays(folder, index, *pose["size"], expected)
        data[arm] = arrays.pop("resolved")[0]
        data.update(arrays)
    return data


def _mass32(film, small, start, end):
    """Separate float32 check in Metal's parent, horizontal, vertical, diagonal order.

    Round each NumPy operation separately. This cannot establish GPU contraction
    or the actual internal values of registers in a retained capture.
    """
    _, h, w, _ = film.shape
    x = np.arange(w)[None, :]
    y = np.arange(start, end)[:, None]
    mass = np.zeros((end - start, w), dtype=np.float32)
    for k, weight in enumerate((9, 3, 3, 1)):
        i = (x // 2 + (k & 1) * (2 * (x % 2) - 1)).clip(0, w // 2 - 1)
        j = (y // 2 + (k >> 1) * (2 * (y % 2) - 1)).clip(0, h // 2 - 1)
        dn = film[2, start:end] - small[2, j, i]
        da = film[3, start:end] - small[3, j, i]
        gate = np.maximum(0, 1 - 4 * (dn * dn).sum(-1) - 12 * (da * da).sum(-1))
        mass += (weight / 16) * (gate * gate)
    return mass


class _BoundaryMass(float):
    """Probe the pinned _refine without changing it or its continuous blend.

    The only strict less-than test on mass is the highlight clamp. Inherited
    division and <= still use the original binary64 value for smoothstep and fallback.
    """

    def __lt__(self, threshold):
        require(threshold == 0.25, "Unexpected strict mass test")
        return float(np.float32(self)) < threshold


def _boundary(film, small, width, height, first, guided, detail, spp):
    """Retest only strict crossings. Separately count effects of rounding the whole input."""
    h, w = height // 2, width // 2
    xs = [oracle._axis(x, w) for x in range(width)]
    mass = np.empty(detail.shape[:2])
    adjusted = detail.copy()
    sensitivity = Counter(
        rounded_input_changed_pixels=0, rounded_input_vs_boundary_pixels=0, smoothstep_changes=0
    )
    for y, row in enumerate(mass, first):
        ys = oracle._axis(y, h)
        for x, axis in enumerate(xs):
            p = y * width + x
            taps = [
                (wx * wy * oracle._gate(film, p, small, j * w + i), j * w + i)
                for j, wy in ys
                for i, wx in axis
            ]
            m = sum(v for v, _ in taps)
            row[x] = m
            # Binary32 can only round up across this exactly representable threshold.
            if m < 0.25 and (rounded := float(np.float32(m))) == 0.25:
                raw = oracle._mean([(v, small[q]) for v, q in taps])
                base = guided[y - first, x].tolist()
                args = film, width, height, p, spp, raw, base
                original = oracle._refine(*args, m)
                require(np.array_equal(original, detail[y - first, x]), "Different scalar replay")
                boundary = oracle._refine(*args, _BoundaryMass(m))
                whole = oracle._refine(*args, rounded)
                adjusted[y - first, x] = boundary
                sensitivity["rounded_input_changed_pixels"] += whole != original
                sensitivity["rounded_input_vs_boundary_pixels"] += whole != boundary
                sensitivity["smoothstep_changes"] += oracle._smooth(m / 0.25) != 1.0
    return mass, adjusted, sensitivity


def _compare(stats, actual, target, start, limit):
    """Count pixels once across planes and channels. Resolve buffers have one plane."""
    require(actual.shape == target.shape, "Mismatched comparison")
    error = np.abs(actual - target)
    scaled = error / (1 + np.abs(target))
    require(np.isfinite(scaled).all(), "Nonfinite comparison")
    above = scaled > limit
    stats["channels"] += scaled.size
    stats["pixels"] += scaled.shape[0] * scaled.shape[1]
    stats["above_channels"] += int(above.sum())
    pixels = above.reshape(*scaled.shape[:2], -1)
    stats["above_pixels"] += int(pixels.any(-1).sum())
    stats["max_abs"] = max(stats["max_abs"], float(error.max()))
    if scaled.max() > stats["max_scaled"]:
        stats["max_scaled"] = float(scaled.max())
        y, x, c = map(int, np.unravel_index(scaled.argmax(), pixels.shape))
        stats["worst_xy_plane_channel"] = [x, start + y, c // 3, c % 3]
    return above


def _residual(device, target):
    error = np.abs(device - target)
    return {
        "max_abs": float(error.max()),
        "max_scaled": float((error / (1 + np.abs(target))).max()),
    }


def _scan(data, spp, rows=16):
    """Compare a single pose in bounded strips. Coordinates are zero-based."""
    film, small, low = (data[k] for k in ("film", "small", "low"))
    _, h, w, _ = film.shape
    require(rows > 0 and rows % 2 == w % 2 == h % 2 == 0, "Expected even strips and dimensions")
    stats = {k: dict.fromkeys(COUNTS, 0) | {"max_abs": 0.0, "max_scaled": 0.0} for k in STAGES}
    counts, examples = Counter(), []
    grid = control._points(w, h)
    for start in range(0, h, rows):
        end = min(start + rows, h)
        top, bottom = max(0, start - 2), min(end + 2, h)
        first, height = start - top, bottom - top
        crop = slice(first, end - top)
        packed = film[:, top:bottom].reshape(-1, 3).tolist()
        guides = small[:, top // 2 : bottom // 2].reshape(-1, 3).tolist()
        filtered = low[:, top // 2 : bottom // 2].reshape(-1, 3).tolist()
        reduced = np.asarray(oracle.reduce_film(packed, w, height)).reshape(
            4, height // 2, w // 2, 3
        )
        expected = reduced[:, first // 2 : (end - top) // 2]
        measured = small[:, start // 2 : end // 2]
        _compare(
            stats["reduce"],
            measured.transpose(1, 2, 0, 3),
            expected.transpose(1, 2, 0, 3),
            start // 2,
            control.TOLERANCE["reduce"],
        )
        limit = control.TOLERANCE["resolve"]
        targets, failures = {}, {}
        for variant, arm in enumerate(ARMS, 1):
            result = oracle.resolve(packed, guides, filtered, w, height, variant=variant, spp=spp)
            targets[arm] = np.asarray(result).reshape(height, w, 3)[crop]
            failures[arm] = _compare(stats[arm], data[arm][start:end], targets[arm], start, limit)
        before = failures["detail"]

        mass, adjusted, sensitivity = _boundary(
            packed, guides, w, height, first, targets["guided"], targets["detail"], spp
        )
        rounded = mass.astype(np.float32)
        single = _mass32(film, small, start, end)
        after = _compare(
            stats["detail_boundary"], data["detail"][start:end], adjusted, start, limit
        )
        flips = (mass < 0.25) != (rounded < 0.25)
        counts.update(sensitivity)
        counts.update(
            pixels=mass.size,
            binary64_equal_quarter=int((mass == 0.25).sum()),
            rounded_equal_quarter=int((rounded == 0.25).sum()),
            float32_equal_quarter=int((single == 0.25).sum()),
            rounded_crossings=int(flips.sum()),
            float32_crossings=int(((mass < 0.25) != (single < 0.25)).sum()),
            rounded_vs_float32_disagreements=int(((rounded < 0.25) != (single < 0.25)).sum()),
            changed_pixels=int((targets["detail"] != adjusted).any(-1).sum()),
            cleared_channels=int((before & ~after).sum()),
            introduced_channels=int((after & ~before).sum()),
            residual_channels=int((before & after).sum()),
            above_outside_crossings=int((before & ~flips[..., None]).sum()),
        )
        for y, x in np.argwhere((before | after).any(-1))[: MAX_EXAMPLES - len(examples)]:
            x, y = int(x), int(y)
            device = data["detail"][start + y, x]
            examples.append(
                {
                    "xy": [x, start + y],
                    "on_sparse_grid": x // 2 in grid["x"] and (start + y) // 2 in grid["y"],
                    "mass_binary64": float(mass[y, x]),
                    "mass_rounded": float(rounded[y, x]),
                    "mass_float32": float(single[y, x]),
                    "above_before": np.flatnonzero(before[y, x]).tolist(),
                    "above_after": np.flatnonzero(after[y, x]).tolist(),
                    "before": _residual(device, targets["detail"][y, x]),
                    "after": _residual(device, adjusted[y, x]),
                }
            )
    require(all(s["channels"] == 3 * w * h for s in stats.values()), "Incomplete scan")
    return {"comparisons": stats, "support": counts, "detail_examples": examples}


def _pool(poses):
    summary = {}
    for stage in STAGES:
        rows = [pose["comparisons"][stage] for pose in poses]
        totals = {k: sum(r[k] for r in rows) for k in COUNTS}
        summary[stage] = {
            **totals,
            **{k: max(r[k] for r in rows) for k in ("max_abs", "max_scaled")},
        }
    return summary


def evaluate(parent: Path, output: Path) -> dict:
    """Pin all inputs on both sides of the CPU scan. Never publish an incomplete scan."""
    source = digest(Path(__file__))
    panel = _pinned(parent, output)
    poses = []
    indexes = Counter()
    support = Counter()
    for pose in panel["poses"]:
        indexes[pose["scene"]] += 1
        data = _load(parent, pose, indexes[pose["scene"]])
        result = _scan(data, panel["trace"]["samples"])
        del data
        support.update(result["support"])
        poses.append({**{k: pose[k] for k in ("scene", "name", "frame", "size")}, **result})
        print(pose["scene"], pose["frame"], result["support"], file=sys.stderr, flush=True)
    require(_pinned(parent, output) == panel and digest(Path(__file__)) == source, "Changed source")
    return {
        "schema": "recon-iv-precision/1",
        "control_sha256": CONTROL,
        "source_sha256": {**PINS, Path(__file__).name: source},
        "receipt_sha256": panel["receipt_sha256"],
        "trace": panel["trace"],
        "scaled_error": panel["scaled_error"],
        "scaled_tolerance": control.TOLERANCE,
        "summary": _pool(poses),
        "support": support,
        "poses": poses,
        "scope": [
            "Shared reduction once per pose. Three scalar resolves use captured guides and OIDN.",
            "Detail boundary rounds mass only in the strict < 0.25 test. Blend stays binary64.",
            "Rounded input counts also pass rounded mass to smoothstep at crossings only.",
            "Separate float32 tap arithmetic tests that predicate only. No GPU register capture.",
            "First 16 failing detail pixels per pose in row order. Zero-based xy and RGB indices.",
            "No OIDN, display, quality, timing or delivery inference.",
        ],
        "speed_credit": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("parent", "output", "dest"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a new report")
    result = evaluate(args.parent, args.output)
    text = _encode(result)
    with args.dest.open("x") as out:
        out.write(text)
    print(_encode({"summary": result["summary"], "support": result["support"]}), end="")


if __name__ == "__main__":
    main()
