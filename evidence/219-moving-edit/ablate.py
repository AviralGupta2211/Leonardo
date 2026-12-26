"""What does each idea bring by itself? One trim of the synthetic film, with every idea alone and together.

    python evidence/219-moving-edit/ablate.py output/ablate              1920 x 822, about ten minutes

First it packs 24 finished pictures in several ways. Then each variant makes the film once from nothing and
trims it three times, by +3, -2 and +1 against the first film. The program is already loaded, so the times are a little
shorter than those of bench.py. All of it is checked by the tools as always.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import statistics
import sys
import time
import zlib
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import media
import parts
import polish
import recut
import reuse
import scene

STORE = reuse.Store
CHOICE = "ABLATE_PACKED"


def chosen(folder: Path, **_) -> reuse.Store:
    return STORE(folder, packed=os.environ[CHOICE] == "yes")


# polish.py works in processes of its own. They read this file again, so the choice has to be made here to reach them.
if CHOICE in os.environ:
    reuse.Store = chosen
VARIANTS = {  # kept pictures are packed, short parts and their length, room for the next edit
    "issue 217: whole pictures, whole pieces": (False, None, 10**12),
    "only packed": (True, None, 10**12),
    "only parts of 12": (False, 12, 10**12),
    "both, parts of 12": (True, 12, 10**12),
    "both, parts of 6": (True, 6, 10**12),
    "both, parts of 24": (True, 24, 10**12),
    "both, parts of 12, no pictures kept": (True, 12, 0),
}


def deflate(data: np.ndarray, level: int, strategy: int) -> bytes:
    coder = zlib.compressobj(level, zlib.DEFLATED, -15, 9, strategy)
    return coder.compress(np.ascontiguousarray(data)) + coder.flush()


def packing(film: Path) -> dict:
    """Share of the plain size, and milliseconds a picture on one processor core."""
    pictures = list(media.read_frames(film))[::6]
    out = {}
    for name, pack in {
            "zlib, level 1": lambda p: deflate(p, 1, zlib.Z_DEFAULT_STRATEGY),
            "PNG, level 1": lambda p: cv2.imencode(".png", p, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1],
            "WebP, lossless": lambda p: cv2.imencode(".webp", p, [cv2.IMWRITE_WEBP_QUALITY, 101])[1],
            "Huffman alone": lambda p: deflate(p, 1, zlib.Z_HUFFMAN_ONLY),
            "over green, over the left, Huffman (used)": reuse.pack}.items():
        began, size = time.process_time(), 0
        for one in pictures:
            size += len(pack(one))
        out[name] = {"share": round(size / sum(p.nbytes for p in pictures), 3),
                     "ms": round(1000 * (time.process_time() - began) / len(pictures))}
    packed = [(reuse.pack(p), p) for p in pictures]
    began = time.process_time()
    assert all(np.array_equal(reuse.unpack(z, p.shape), p) for z, p in packed)
    out["reading the used one back"] = {"ms": round(1000 * (time.process_time() - began) / len(pictures))}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--height", type=int, default=822)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists: choose a new folder")
    size = (round(args.height * 1920 / 822 / 2) * 2, args.height)
    shot = args.out / "shot"
    build.build(shot, scene.recipe(), size)
    base = json.loads((shot / "plan.json").read_text("utf-8"))
    result = {"size": size, "variants": {}}
    for name, (packed, length, limit) in VARIANTS.items():
        out, times = args.out / f"variant-{len(result['variants'])}", []
        os.environ[CHOICE], reuse.Store = "yes" if packed else "no", chosen
        parts.LENGTH = length or 12
        film = functools.partial(polish.polish, keep=True) if length is None else functools.partial(parts.make, limit=limit)
        for by in (0, 3, -2, 1):
            recut.write(recut.roll(base, 1, by) if by else base, shot / "now.json")
            began = time.perf_counter()
            film(shot / "now.json", shot, out, wav=True)
            times.append(time.perf_counter() - began)
        result["variants"][name] = {
            "first_film_seconds": round(times[0], 1), "trim_seconds": [round(t, 1) for t in times[1:]],
            "trim_median": round(statistics.median(times[1:]), 1), "film_mb": round((out / "film.mp4").stat().st_size / 1e6, 1),
            "kept_mb": round(sum(f.stat().st_size for k in ("kept", "pieces", "parts") for f in (out / k).rglob("*")
                                 if f.is_file()) / 1e6)}
        print(name, result["variants"][name], flush=True)
    kept = [v["kept_mb"] for v in result["variants"].values()]
    if not (kept[1] < 0.8 * kept[0] and kept[3] < 0.8 * kept[2]):
        raise RuntimeError(f"the choice to pack did not reach the tools: {kept}")
    result["packing"] = packing(args.out / "variant-0/film.mp4")
    (args.out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
