"""Are two finished films the same, picture by picture and sample by sample?

    python evidence/217-selective-edit/compare.py output/full output/reused
    python evidence/217-selective-edit/compare.py output/full output/reused 96000     the click must be there

It uses ffmpeg and ffprobe and knows nothing about plans, stores or what was reused. It exits with 1
at any difference. Each folder holds what `polish.py --wav` writes: film.mp4 and sound.wav.
"""

from __future__ import annotations

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

# The fixture runs at 48 kHz and 24 fps. AAC may spread the leading edge of a click.
RATE = 48_000
AAC_TOLERANCE = RATE // 24 // 10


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


def onset(sound: np.ndarray) -> int | None:
    """The first sample of the click, or None without one: the first jump that the smooth bed cannot make."""
    jumps = np.flatnonzero(np.abs(np.diff(sound[:, 0].astype(np.float64), prepend=0.0)) > 0.1 * 2**31)
    return int(jumps[0]) if len(jumps) else None


def movie_onset(film: Path, sound: np.ndarray) -> int | None:
    """Place the decoded click on the movie clock, including gaps before or within the track."""
    offset = onset(sound)
    if offset is None:
        return None
    # Raw PCM has no timestamps. Find the decoded frame containing the click without
    # padding, stretching or dropping any of the samples used by the equality check.
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=time_base,sample_rate,channels:frame=pts,nb_samples", "-of", "json", str(film),
    ], capture_output=True, check=True)
    info = json.loads(probe.stdout)
    if len(info["streams"]) != 1:
        return None
    track = info["streams"][0]
    if int(track["sample_rate"]) != RATE or track["channels"] != 2:
        return None
    for frame in info["frames"]:
        if offset < frame["nb_samples"]:
            if "pts" not in frame:
                return None
            return round(frame["pts"] * Fraction(track["time_base"]) * RATE) + offset
        offset -= frame["nb_samples"]
    return None


def compare(first: Path, second: Path, click: int | None = None) -> dict:
    """Compare decoded content and optionally verify the cue in both WAVs and both movies."""
    a, b = picture_hashes(first / "film.mp4"), picture_hashes(second / "film.mp4")
    result = {"pictures": [len(a), len(b)], "different_pictures": differing(a, b)}
    for key, name in (("sound", "sound.wav"), ("coded_sound", "film.mp4")):
        x, y = samples(first / name), samples(second / name)
        same = x.shape == y.shape
        result[key] = {"samples": [len(x), len(y)],
                       "different_samples": int((x != y).any(1).sum()) if same else max(len(x), len(y))}
        if key == "sound":
            result[key]["click"] = [onset(x), onset(y)]
        elif click is not None:
            result[key]["click"] = [movie_onset(first / name, x), movie_onset(second / name, y)]
    if click is not None:
        result["click_in_place"] = result["sound"]["click"] == [click, click] and all(
            at is not None and abs(at - click) <= AAC_TOLERANCE
            for at in result["coded_sound"]["click"]
        )
    result["same"] = not (result["different_pictures"] or not a or len(a) != len(b)
                          or result["sound"]["different_samples"] or result["coded_sound"]["different_samples"]
                          or not result.get("click_in_place", True))
    return result


if __name__ == "__main__":
    answer = compare(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else None)
    print(json.dumps(answer, indent=1))
    sys.exit(0 if answer["same"] else 1)
