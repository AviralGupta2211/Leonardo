"""Bounded, read-only decoder for the pre-cleared private LGR experiment.

Do not feed a new clip to this adapter. Use the exact read-only input listed
in evidence/151-calibre. No source audio is used or requested.
"""

import hashlib
import json
import math
import os
import stat
import subprocess
from pathlib import Path

import numpy as np

SOURCE = "91d3e1b9d46139cd86c44e046b564c8024b9e2c4c347024610a8f3206af48796"
TITLE = "Clicking a 1959 Cherry mechanical keyboard switch"
URL = (
    "https://commons.wikimedia.org/wiki/File:Clicking_a_1959_Cherry_mechanical_keyboard_switch.webm"
)
LICENSE = "https://creativecommons.org/licenses/by/3.0/"
COUNT = 356
SHAPE = (1080, 1920, 3)


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def physical(path, *, folder=False):
    path = Path(path)
    attr = path.lstat()
    need(path.absolute() == path.resolve(strict=True), "linked path")
    need(
        stat.S_ISDIR(attr.st_mode) if folder else stat.S_ISREG(attr.st_mode) and attr.st_nlink == 1,
        "physical file or directory",
    )
    return path


def digest(path):
    with physical(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fresh(path):
    physical(path.parent, folder=True)
    need(path.name not in ("", ".", "..") and not os.path.lexists(path), "fresh destination")
    return path


def canonical(data):
    return (json.dumps(data, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()


def write(path, data):
    with fresh(path).open("xb") as f:
        f.write(canonical(data))


def read(path):
    raw = physical(path).read_bytes()
    obj = json.loads(raw)
    need(type(obj) is dict and canonical(obj) == raw, "noncanonical record")
    return obj


def original(path):
    path = physical(path)
    need(not path.stat().st_mode & 0o222 and digest(path) == SOURCE, "expected read-only original")
    return ["-protocol_whitelist", "file", "-f", "matroska", "-i", str(path.absolute())]


def rights(path):
    original(path)
    return {
        "original": SOURCE,
        "author": "LGR",
        "title": TITLE,
        "source": URL,
        "license": LICENSE,
        "obtained": "2026-12-22",
        "purpose": "Private compositing and timing study",
        "modifications": "Trimmed, conformed from photographed frames, new CGI, edit, sound and titles. Original audio omitted.",
        "notice": "No affiliation, endorsement or performer release implied. Keep local.",
    }


def clock(times):
    need(type(times) is list and len(times) == COUNT, "frame count")
    for i, t in enumerate(times):
        need(type(t) is int and abs((t - 7) * 60 - i * 1001) <= 30, "unexpected timestamp")
    return times


def probe(path):
    output = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            *original(path),
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=time_base,width,height,codec_name,pix_fmt:frame=pts",
            "-of",
            "json",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        check=True,
        timeout=90,
    )
    metadata = json.loads(output.stdout)
    need(
        metadata["streams"]
        == [
            {
                "width": 1920,
                "height": 1080,
                "codec_name": "vp9",
                "time_base": "1/1000",
                "pix_fmt": "yuv420p",
            }
        ],
        "different source",
    )
    return clock([row["pts"] for row in metadata["frames"][:COUNT]])


def frames(path):
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "2",
        *original(path),
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        str(COUNT),
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "1",
        "-f",
        "rawvideo",
        "-",
    ]
    size = math.prod(SHAPE)
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as process:
        try:
            for n in range(COUNT):
                raw = process.stdout.read(size)
                need(len(raw) == size, "incomplete decode")
                yield n, np.frombuffer(raw, dtype=np.uint8).reshape(SHAPE)
            need(not process.stdout.read(1) and process.wait(timeout=10) == 0, "bad decoder exit")
        finally:
            if process.poll() is None:
                process.kill()
    original(path)


def conform(times):
    """Place 142 film frame centres on the real clock, no synthetic finger motion."""
    clock(times)
    # Timestamp refers to the source exposure itself. Anchor first frame at
    # elapsed zero and choose closest, using earlier time for an exact tie.
    timeline = []
    for i in range(142):
        k = min(range(COUNT), key=lambda j: abs(24 * (times[j] - times[0]) - 1000 * i))
        err = times[k] - times[0] - 1000 * i / 24
        need(abs(err) <= 8.5, "excessive timing error")
        timeline.append({"frame": i + 1, "source": k, "error_ms": round(err, 5)})
    return timeline
