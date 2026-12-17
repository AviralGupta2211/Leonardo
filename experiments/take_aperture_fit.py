"""Search compact rational apertures in Capsule, using only public development data."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from experiments import take_aperture as aperture
from experiments import take_lattice as lattice
from experiments.capsule import Capsule

FRAMES = (1, 24, 48, 72, 96)


def expression(k, a, b):
    """x is squared distance divided by 16. Zero at the support boundary."""
    return (
        [1, "x", "-"] + [1, "x", "-", "*"] * (k - 1) + [b, "x", "*", a, "+", "x", "*", 1, "+", "/"]
    )


def expand(profile):
    """Minimum relative entropy correction to enforce unit mass and exact centroid."""
    phase = np.arange(256)[:, None] / 256
    z = np.arange(-3, 5)[None, :] - phase
    w = np.interp(z * z / 16, np.arange(256) / 255, profile)
    if not np.isfinite(w).all() or w.min() < 0 or np.any(w.sum(axis=1) <= 0):
        raise ValueError("Invalid radial response")
    w /= w.sum(axis=1, keepdims=True)
    for _ in range(6):
        mean = np.sum(w * z, axis=1, keepdims=True)
        variance = np.sum(w * (z - mean) ** 2, axis=1, keepdims=True)
        if np.any(variance < 0.01):
            raise ValueError("Degenerate profile")
        w *= np.exp(-z * mean / variance)
        w /= w.sum(axis=1, keepdims=True)
    aperture.validate(w)
    return w


def profiles():
    # Vary central width and shoulder decay separately.
    return [
        (k, float(s - k), float(b))
        for k in (2, 5, 8, 11, 13)
        for s in (8, 10, 12, 14, 16, 18)
        if s >= k
        for b in (0, 32, 96)
    ]


def read_training(base):
    """Fixed stratification. Use high-error and random interior tiles, never fresh shots."""
    with Image.open(base / "scene" / "capture.png") as im:
        plate = np.asarray(im)
    offsets = json.loads((base / "scene" / "gate.json").read_text())["offsets"]
    rng = np.random.default_rng(42305)
    tiles, refs, px, py = [], [], [], []
    for f in FRAMES:
        x, y = offsets[f - 1]
        a, p = lattice.axis(x)
        b, q = lattice.axis(y)
        with Image.open(base / "direct" / f"frame_{f:04}.png") as im:
            ref = np.asarray(im, dtype=np.float32)
        raw = np.asarray(lattice.reconstruct(plate.astype(np.float32), (x, y), None))
        blocks = np.abs(ref - raw)[:352].reshape(22, 16, 40, 16, 3).mean(axis=(1, 3, 4))
        grid = np.mgrid[1:21, 1:39].reshape(2, -1).T
        rank = grid[blocks[1:21, 1:39].reshape(-1).argsort(kind="stable")[::-1]]
        for row, col in np.vstack([rank[:10], rng.choice(rank[10:], size=10, replace=False)]):
            i, j = row * 16, col * 16
            u, v = b + 2 * i - 5, a + 2 * j - 5
            tiles.append(plate[u : u + 42, v : v + 42])
            refs.append(ref[i : i + 16, j : j + 16])
            px.append(p)
            py.append(q)
    return np.asarray(tiles, dtype=np.float32), np.asarray(refs), px, py


def luma(x):
    return (x[..., 0] * 0.299 + x[..., 1] * 0.587 + x[..., 2] * 0.114).reshape(len(x), -1)


def loss(a, b):
    """Continuous proxy, no rounding. Include brightness, chroma and a tail penalty."""
    x, y = luma(a), luma(b)
    risk = (x - y).var(axis=1) / (x.var(axis=1) + y.var(axis=1) + (255 * 0.03) ** 2)
    return float(
        np.abs(a - b).mean()
        + np.abs(x - y).mean()
        + 60 * risk.mean()
        + 22 * np.sort(risk)[-10:].mean()
    )


def project(tiles, weights, px, py):
    cols = np.zeros((len(tiles), 18, 42, 3), dtype=np.float32)
    out = np.zeros((len(tiles), 18, 18, 3), dtype=np.float32)
    for k in range(8):
        cols += tiles[:, k : k + 36 : 2] * weights[py, k, None, None, None]
    for k in range(8):
        out += cols[:, :, k : k + 36 : 2] * weights[px, k, None, None, None]
    return out


def contaminate(tiles, seed=8515):
    """Paired, achromatic shot and low-frequency latent error. Training stress only."""
    rng = np.random.default_rng(seed)
    shape = (*tiles.shape[:-1], 1)
    high = rng.standard_normal(shape).astype(np.float32)
    smooth = rng.standard_normal(shape).astype(np.float32)
    for i in (1, 2):
        smooth = (smooth + np.roll(smooth, -1, i) + np.roll(smooth, 1, i)) / np.sqrt(np.float32(3))
    amplitude = np.sqrt(tiles.mean(axis=3, keepdims=True) / 110.0)
    return np.clip(tiles + amplitude * (high * 1.5 + smooth * 1.3), 0, 255)


def discover(base, robust=False):
    start = time.perf_counter()
    shapes = profiles()
    with Capsule() as box:
        signals = box.run([expression(*s) for s in shapes], (np.arange(256) / 255).tolist())
        proof = box.proof
    tables = [expand(s) for s in signals]
    tiles, ref, px, py = read_training(base)
    if robust:
        tiles = contaminate(tiles)
    history = []
    for bend in (0.66, 0.83, 0.92, 0.96, 0.98):
        extended = tiles / (1 - (bend / 255) * tiles)
        for index, weights in enumerate(tables):
            light = project(extended, weights.astype(np.float32), px, py)
            display = light / (1 + (bend / 255) * light)
            for rate in (0, 0.0625, 0.125, 0.1875):
                output = aperture.finish(display, rate)[:, 1:-1, 1:-1]
                history.append((loss(ref, output), index, bend, rate))
    best, i, bend, rate = min(history)
    return {
        "schema": "aperture-1",
        "robust": robust,
        "proof": proof,
        "shapes": shapes,
        "trials": history,
        "selection": i,
        "program": expression(*shapes[i]),
        "objective": best,
        "bend": bend,
        "rate": rate,
        "weights": tables[i].tolist(),
        "elapsed_s": time.perf_counter() - start,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("result", type=Path)
    p.add_argument("--robust", action="store_true")
    args = p.parse_args()
    payload = discover(args.source, args.robust)
    with args.result.open("x") as dest:
        json.dump(payload, dest, allow_nan=False)
        dest.write("\n")
    print(
        "trials",
        len(payload["trials"]),
        "selected",
        payload["shapes"][payload["selection"]],
        payload["bend"],
        payload["rate"],
        payload["objective"],
        payload["elapsed_s"],
    )
