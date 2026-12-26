"""Are two finished films the same, picture by picture and sample by sample?

    python evidence/217-selective-edit/compare.py output/full output/reused

It decodes both with ffmpeg and knows nothing about plans, stores or what was reused. It exits with 1
at any difference. Each folder holds what `polish.py --wav` writes: film.mp4 and sound.wav.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np


def decode(path: Path, *options: str) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), *options, "-"],
                          capture_output=True, check=True).stdout


def picture_hashes(film: Path) -> list[str]:
    text = decode(film, "-map", "0:v", "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256").decode()
    return [line.rpartition(",")[2].strip() for line in text.splitlines() if line[:1].isdigit()]


def samples(path: Path) -> np.ndarray:
    return np.frombuffer(decode(path, "-map", "0:a", "-c:a", "pcm_s32le", "-f", "s32le"), "<i4").reshape(-1, 2)


def differing(a: list, b: list) -> list[int]:
    return [n for n in range(max(len(a), len(b))) if a[n:n + 1] != b[n:n + 1]]


def onset(sound: np.ndarray) -> int:
    """The first sample of the click: the first jump that the smooth bed cannot make."""
    return int(np.argmax(np.abs(np.diff(sound[:, 0].astype(np.float64))) > 0.1 * 2**31)) + 1


def compare(first: Path, second: Path) -> dict:
    a, b = picture_hashes(first / "film.mp4"), picture_hashes(second / "film.mp4")
    result = {"pictures": [len(a), len(b)], "different_pictures": differing(a, b)}
    for key, name in (("sound", "sound.wav"), ("coded_sound", "film.mp4")):
        x, y = samples(first / name), samples(second / name)
        same = x.shape == y.shape
        result[key] = {"samples": [len(x), len(y)],
                       "different_samples": int((x != y).any(1).sum()) if same else max(len(x), len(y))}
        if key == "sound":
            result[key]["click"] = [onset(x), onset(y)]
    result["same"] = not (result["different_pictures"] or not a or len(a) != len(b)
                          or result["sound"]["different_samples"] or result["coded_sound"]["different_samples"])
    return result


if __name__ == "__main__":
    answer = compare(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(answer, indent=1))
    sys.exit(0 if answer["same"] else 1)
