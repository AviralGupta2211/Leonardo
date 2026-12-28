"""Counterexamples from #220 and a native-size independent diagnostic on the same pictures."""

import json

import cv2
import numpy as np

from .stability import scan

CASES = ("fixed", "slide", "flush", "phase", "slidePlus")


def scene(case, frames=17):
    if case not in CASES:
        raise ValueError("unknown case")
    rng = np.random.default_rng(71)
    tile = rng.integers(-11, 12, size=(268 + frames, 240), dtype=np.int16)
    stripes = np.tile(np.arange(240) % 4 == 0, (268, 1))
    grain = rng.choice([-1, 1], size=(268, 240)) * 13
    for i in range(frames):
        offset = i if case in ("slide", "slidePlus") else 0
        center = 128 + tile[offset : offset + 268].copy()
        phase = 1 if i % 2 else -1
        if case == "flush":
            center += 13 * phase
        elif case == "phase":
            center[stripes] += 28 * phase
            center[np.roll(stripes, 1, axis=1)] -= 28 * phase
        elif case == "slidePlus":
            center += (phase * grain).astype(np.int16)
        picture = np.full((804, 1920), 118, np.uint8)
        picture[268:536, 480:720] = center
        yield picture


def run():
    cv2.setNumThreads(1)
    results = {}
    for case in CASES:
        shot = scan(scene(case), [1])["shots"][0]
        results[case] = {key: shot[key] for key in ("raw", "tracked", "coverage", "unknown_tiles")}
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
