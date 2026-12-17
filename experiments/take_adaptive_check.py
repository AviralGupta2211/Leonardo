"""Offline measurements. Run as a module from the directory containing experiments."""

import argparse
import json
import os
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from experiments import take_adaptive as adaptive
from experiments import take_lattice as lattice
from experiments import take_metrics as metrics

_FRAMES = (1, 24, 48, 72, 96)
_FIELDS = ("edges", "ramps", "texture", "highlights")
_FIELDS_XY = ((-58, 58), (-3.5, -12.25), (0.137, -0.179), (57.87, 51.01))
_KEYS = ("luma_mae", "ssim", "min_block_ssim", "rgb_mae", "max_tile_mae")


def _report(label, a, b):
    print(label, "lattice", " ".join(f"{x:.8f}" for x in a))
    print(label, "adaptive", " ".join(f"{x:.8f}" for x in b))
    if label == "held-out":
        return all(y < x for x, y in zip(a, b, strict=True))
    return b[0] < a[0] and b[1] > a[1] and b[2] > a[2]


def _row(reference, candidate):
    m, _ = metrics._measure(1, reference, candidate, None)
    return [m[k] for k in _KEYS]


def _profiles(weights):
    from experiments import take_kernel as kernel

    # Extend both ends using the same random fields. The nearest two output
    # neighbours require two extra taps per side and diffusion needs one more.
    def samples(delta):
        with patch.object(kernel, "_OFFSETS", kernel._OFFSETS + delta):
            return kernel._profiles(kernel._CHECK, 16, 48)

    left, target = samples(-4)
    right, check = samples(4)
    np.testing.assert_array_equal(target, check)
    samples16 = np.concatenate((left, right), axis=-1)
    table = np.array(weights)

    def integrate(z, start):
        return np.einsum("fi,fpi->fp", table, z[..., start : start + 8])

    def apply(z, operation):
        # Constant in y. Pack independent profiles into the channel axis.
        v = z.reshape(-1, z.shape[-1]).T[None]
        return operation(v)[0].T.reshape(z.shape)

    before = integrate(samples16, 4)
    z = apply(samples16, adaptive._prepare)
    light = np.stack([integrate(z, i) for i in (2, 4, 6)], axis=-1)
    after = apply(light, adaptive._finish)[..., 1]

    def stats(prediction):
        e = prediction - target
        groups = np.abs(e).reshape(256, 4, -1).mean((0, 2))
        return [
            kernel._objective(e[None])[0],
            np.abs(e).mean(),
            np.sqrt((e**2).mean()),
            *groups,
        ]

    print("objective MAE RMSE", *kernel._GROUPS)
    return _report("held-out", stats(before), stats(after))


def _pattern(kind, shift=None):
    """Integrate a separable synthetic irradiance field on each film independently."""
    pitch = 1 if shift is None else 2
    t = (np.arange(64) + 0.5) / 32 - 1
    w = (
        0.35875
        + 0.48829 * np.cos(np.pi * t)
        + 0.14128 * np.cos(2 * np.pi * t)
        + 0.01168 * np.cos(3 * np.pi * t)
    )
    w /= w.sum()

    def axis(dim):
        if shift is None:
            center = np.arange((1536, 976)[dim])
        else:
            center = 128.5 + 2 * (shift[dim] + np.arange((640, 360)[dim]))
        x = center[:, None] + 1.5 * pitch * t
        angle = 2 * np.pi * (x + 0.37) / (31.7, 23.3)[dim]
        if kind == "edges":
            z = 0.5 + 0.5 * np.tanh(15 * np.sin(angle))
        elif kind == "ramps":
            z = np.clip(0.5 + 1.2 * np.sin(angle), 0, 1)
        elif kind == "texture":
            z = 0.5 + 0.48 * np.cos(2 * np.pi * (0.16, 0.21)[dim] * x)
        else:
            z = np.exp(54 * (np.cos(angle) - 1))
        return z @ w

    field = axis(1)[:, None] * axis(0)
    exposure = 18 if kind == "highlights" else 1.2
    light = 0.015 + exposure * field[..., None] * np.array([1.0, 0.6, 0.3])
    return np.rint(255 * (light / (light + 0.6)) ** 0.6).astype(np.uint8)


def _synthetic(weights):
    print(*_KEYS)
    improved = True
    for kind in _FIELDS:
        gate = _pattern(kind).astype(np.float32)
        frames = adaptive._frames(gate, _FIELDS_XY, weights)
        for shift, result in zip(_FIELDS_XY, frames, strict=True):
            ref = Image.fromarray(_pattern(kind, shift))
            improved &= _report(
                (kind, shift),
                _row(ref, lattice.reconstruct(gate, shift, weights)),
                _row(ref, result),
            )
    return improved


def _allowed(path, suffix):
    """Fail closed on redirects and unrelated folders before opening any input."""
    parts = Path(suffix).parts
    if path.parts[-len(parts) :] != parts or any(
        part.lower().startswith("trial-") for part in path.absolute().parts
    ):
        raise ValueError(f"Expected development path ending in {suffix}")
    absolute = Path(os.path.abspath(path))
    if absolute.resolve() != absolute:
        raise ValueError("Input symlink")
    return absolute


def _reference(root, i):
    if i not in _FRAMES:
        raise ValueError("Outside the development frame list")
    name = f"direct/frame_{i:04d}.png"
    return metrics._read(_allowed(root / name, f"evidence/21-atelier/plate/{name}"))


def _glass(root, src, offsets, weights):
    with Image.open(src) as plate:
        pixels = np.asarray(plate, dtype=np.float32)
    rows = []
    improved = True
    shifts = [offsets[i - 1] for i in _FRAMES]
    frames = adaptive._frames(pixels, shifts, weights)
    for i, xy, b in zip(_FRAMES, shifts, frames, strict=True):
        ref = _reference(root, i)
        a = lattice.reconstruct(pixels, xy, weights)
        pair = [_row(ref, image) for image in (a, b)]
        rows.append(pair)
        improved &= _report(i, *pair)
    _report("mean", *np.mean(rows, axis=0))
    return improved


def _benchmark(src, offsets, weights, direction, repeat):
    if direction == "vertical":
        offsets = [(y, x) for x, y in offsets]
    methods = [("lattice", lattice.develop), ("adaptive", adaptive.develop)]
    times = {name: [] for name, _ in methods}
    for _ in range(repeat):
        for name, develop in methods:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                wall, cpu = time.perf_counter(), time.process_time()
                develop(src, dest, offsets, weights)
                elapsed = time.perf_counter() - wall, time.process_time() - cpu
                times[name].append(elapsed)
                if len(list(dest.glob("frame_*.png"))) != 96:
                    raise RuntimeError("Incomplete timeline")
        methods.reverse()
    for name, results in times.items():
        wall, cpu = map(statistics.median, zip(*results))
        print(direction, name, f"96 frames median wall {wall:.4f}s CPU {cpu:.4f}s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("glass", type=Path)
    parser.add_argument("--timing", choices=("horizontal", "vertical", "both"))
    parser.add_argument("--timing-only", action="store_true", help="Skip all reference reads")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    if args.repeat < 1 or (args.timing_only and not args.timing):
        parser.error("Use a positive repeat and specify --timing with --timing-only")
    table = _allowed(args.table, "evidence/20-studio/filter.json")
    root = _allowed(args.glass, "evidence/21-atelier/plate")
    src = _allowed(root / "scene/capture.png", "evidence/21-atelier/plate/scene/capture.png")
    gate = _allowed(root / "scene/gate.json", "evidence/21-atelier/plate/scene/gate.json")
    weights = json.loads(table.read_text())["weights"]
    offsets = json.loads(gate.read_text())["offsets"]
    if len(offsets) != 96 or any(y != 0 for x, y in offsets):
        raise ValueError("Expected the 96 horizontal glass01 offsets")
    improved = True
    if not args.timing_only:
        improved &= _profiles(weights)
        improved &= _synthetic(weights)
        improved &= _glass(root, src, offsets, weights)
    if args.timing:
        axes = ("horizontal", "vertical") if args.timing == "both" else (args.timing,)
        for direction in axes:
            _benchmark(src, offsets, weights, direction, args.repeat)
    if not improved:
        raise SystemExit("At least one comparison failed to improve")


if __name__ == "__main__":
    main()
