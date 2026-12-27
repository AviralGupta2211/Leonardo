"""Is this film the right one? Says so without knowing how it was made.

    python evidence/219-moving-edit/judge.py clean/film.mp4 clean/sound.wav new/film.mp4 new/sound.wav 144 216000

Frozen before timing and strengthened after review to check the native audio and video clocks.
It imports nothing from the finishing tools. Pictures are read twice,
by the ffmpeg program and by the decoder that OpenCV brings along, a build of its own. The WAV file is taken apart here by
hand. Every picture, its place in time, every sample and the strike are compared with a film made from
nothing. A stream that is missing, empty, short or late is a fault in either film, also in both at once: two
films that share a fault are not two right ones. It exits with 1 at any fault.
"""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

FPS, RATE = 24, 48_000


def wave(path: Path) -> np.ndarray:
    """A 24 bit stereo WAV file, chunk by chunk."""
    raw = path.read_bytes()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("no WAV file")
    at, form, data = 12, None, None
    while at + 8 <= len(raw):
        name, size = raw[at:at + 4], struct.unpack("<I", raw[at + 4:at + 8])[0]
        body = raw[at + 8:at + 8 + size]
        if name == b"fmt ":
            form = struct.unpack("<HHIIHH", body[:16])
        if name == b"data":
            if len(body) != size:
                raise ValueError("the sound file is cut short")
            data = body
        at += 8 + size + size % 2
    if form is None or data is None or form[1:3] != (2, RATE) or form[5] != 24:
        raise ValueError(f"expected 24 bit stereo at {RATE}")
    three = np.frombuffer(data, np.uint8).reshape(-1, 3)
    return (np.pad(three, ((0, 0), (1, 0))).copy().view("<i4").reshape(-1, 2)) >> 8


def strike(sound: np.ndarray) -> int | None:
    """The sample where the strike begins: the first of the hardest jumps. None if nothing in it is that hard."""
    if len(sound) < 2:
        return None
    jump = np.abs(np.diff(sound[:, 0].astype(np.int64), prepend=0))
    top = int(jump.max())
    return int(np.argmax(jump > 0.6 * top)) if top > 0.1 * 2**23 else None


def pictures(film: Path) -> tuple[list[str], list[str], list[Fraction]]:
    """A hash of every picture by each decoder, and its time in frames."""
    # Keep the start offset and the demuxer's ticks. The default encoder time base rounds small delays away.
    done = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-err_detect", "explode", "-copyts", "-i", str(film),
                           "-map", "0:v", "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-f", "framehash",
                           "-hash", "sha256", "-"], capture_output=True, check=False)
    if done.returncode or done.stderr.strip():
        raise ValueError(f"does not decode: {done.stderr.decode('utf-8', 'replace')[-200:]}")
    rows = done.stdout.decode().splitlines()
    base = next((Fraction(r.split(": ")[1]) for r in rows if r.startswith("#tb 0")), None)
    rows = [[c.strip() for c in r.split(",")] for r in rows if r[:1].isdigit()]
    if not base or any(int(row[3]) * base * FPS != 1 for row in rows):
        raise ValueError("a picture has the wrong duration")
    other, reader = [], cv2.VideoCapture(str(film))
    while True:
        good, one = reader.read()
        if not good:
            break
        other.append(hashlib.sha256(one.tobytes()).hexdigest())
    return [r[-1] for r in rows], other, [int(r[2]) * base * FPS for r in rows]


def coded_sound(film: Path) -> np.ndarray:
    done = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(film), "-map", "0:a", "-f", "s32le", "-c:a",
                           "pcm_s32le", "-"], capture_output=True, check=False)
    if done.returncode:
        raise ValueError("has no sound that decodes")
    return np.frombuffer(done.stdout, "<i4").reshape(-1, 2) >> 8


def sound_clock(film: Path) -> list[tuple[Fraction, int]]:
    """When each block of the coded sound is played, in samples on the clock of the film, and how long it is.

    Read with ffprobe. The samples alone do not show it: a player waits where the time stamps have a gap.
    """
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                           "stream=time_base,sample_rate,channels:frame=pts,nb_samples", "-of", "json", str(film)],
                          capture_output=True, check=False)
    told = json.loads(done.stdout or "{}")
    if done.returncode or len(told.get("streams", [])) != 1:
        raise ValueError("has not one track of sound")
    track = told["streams"][0]
    if (int(track["sample_rate"]), track["channels"]) != (RATE, 2) or any("pts" not in f for f in told["frames"]):
        raise ValueError(f"expected stereo at {RATE} with a time for every block")
    return [(f["pts"] * Fraction(track["time_base"]) * RATE, f["nb_samples"]) for f in told["frames"]]


def played(clock: list[tuple[Fraction, int]], sample: int | None) -> int | None:
    """When a sample of the decoded sound is heard, in samples from the start of the film."""
    for at, length in clock:
        if sample is not None and sample < length:
            return round(at) + sample
        sample = None if sample is None else sample - length
    return None


def look(film: Path, sound: Path, frames: int, cue: int) -> tuple[dict, list[str]]:
    """What is in one film, and what is wrong with it by itself."""
    faults, seen = [], {}
    try:
        one, two, times = pictures(film)
        seen["pictures"], seen["pictures_by_opencv"] = one, two
        if len(one) != frames or len(two) != frames:
            faults.append(f"{len(one)} and {len(two)} pictures, not {frames}")
        if times != list(range(len(times))):
            faults.append("a picture is not on its place in time")
    except (ValueError, OSError) as error:
        faults.append(f"pictures: {error}")
    try:
        seen["sound"] = wave(sound)
        if len(seen["sound"]) != frames * RATE // FPS:
            faults.append(f"{len(seen['sound'])} samples, not {frames * RATE // FPS}")
        seen["strike"] = strike(seen["sound"])
        if seen["strike"] != cue:
            faults.append(f"the strike is at {seen['strike']}, not {cue}")
    except (ValueError, OSError) as error:
        faults.append(f"sound: {error}")
    try:
        seen["coded"] = coded_sound(film)
        if not frames * RATE // FPS <= len(seen["coded"]) < frames * RATE // FPS + 2048:
            faults.append(f"{len(seen['coded'])} coded samples")
        clock, due = sound_clock(film), 0
        late = []
        for at, length in clock:
            late += [at - due] if at != due else []
            due += length
        if late:
            faults.append(f"{len(late)} blocks of sound are not on their place in time, the first by {float(late[0]):g} samples")
        # Coding smears a strike over some samples. It may not move it by a tenth of a picture.
        at = seen["strike_of_the_film"] = played(clock, strike(seen["coded"]))
        if at is None or abs(at - cue) > RATE // FPS // 10:
            faults.append(f"the strike of the delivered film is at {at}, not {cue}")
    except (ValueError, OSError) as error:
        faults.append(f"sound of the film: {error}")
    return seen, faults


def judge(good: tuple[Path, Path], film: tuple[Path, Path], frames: int, cue: int) -> dict:
    """`good` was made from nothing. Each is a film and its sound before coding."""
    (a, wrong_a), (b, wrong_b) = (look(*one, frames, cue) for one in (good, film))
    faults = [f"reference: {w}" for w in wrong_a] + wrong_b
    out = {}
    for key in ("pictures", "pictures_by_opencv"):
        x, y = a.get(key, []), b.get(key, [])
        out[f"different_{key}"] = [n for n in range(max(len(x), len(y))) if x[n:n + 1] != y[n:n + 1]]
        if out[f"different_{key}"]:
            faults.append(f"{len(out[f'different_{key}'])} different {key.replace('_', ' ')}")
    for key in ("sound", "coded"):
        x, y = a.get(key), b.get(key)
        same = x is not None and y is not None and x.shape == y.shape and len(x) > 0
        out[f"different_{key}_samples"] = int((x != y).any(1).sum()) if same else None
        if not same or out[f"different_{key}_samples"]:
            faults.append(f"the {key} differs")
    return {"right": not faults, "faults": faults, **out, "strike": b.get("strike"),
            "strike_of_the_film": b.get("strike_of_the_film")}


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:5]]
    answer = judge((paths[0], paths[1]), (paths[2], paths[3]), int(sys.argv[5]), int(sys.argv[6]))
    print(json.dumps(answer, indent=1))
    sys.exit(0 if answer["right"] else 1)
