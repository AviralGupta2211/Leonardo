"""Check display-referred PNG/WAV returns against verified media. No native host qualification.

Run python -m experiments.studio_exchange.conform Film Original|Revision D R.
Frames start at 1. Pixel coordinates and per-channel sample indices start at 0.
"""

import json
import stat
import struct
import sys
from bisect import bisect_right
from pathlib import Path

from . import media


def _pcm(path, frames, bits):
    import numpy as np

    data = path.read_bytes()
    media._wav(data, frames, bits)
    offset = 12
    while True:  # _wav verified exactly one data chunk, including RIFF padding.
        tag, length = struct.unpack_from("<4sI", data, offset)
        offset += 8
        if tag == b"data":
            break
        offset += length + (length & 1)
    payload = memoryview(data)[offset : offset + length]
    if bits == 16:
        return np.frombuffer(payload, "<i2").astype(np.int32)
    low, mid, high = np.frombuffer(payload, np.uint8).reshape(-1, 3).T
    signed = high.view(np.int8).astype(np.int32)
    return (signed * 256 + mid) * 256 + low


def _image(path, size, depth=8, channels=3, *, returned=False):
    import cv2
    import numpy as np

    data = path.read_bytes()
    try:
        # Only D has already passed full PNG integrity checks during media verification.
        if returned:
            media._png(data, size, 8, 2)
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    except (cv2.error, ValueError) as exc:
        raise ValueError(f"Invalid PNG {path.name}") from exc
    shape = (size[1], size[0], channels)
    if image is None or image.shape != shape or image.dtype != f"uint{depth}":
        raise ValueError(f"Wrong or undecodable raster {path.name}")
    return image


def _reference(edit, root, shot, frame, name):
    import numpy as np

    size, title = edit["size"], edit["title"]
    plate = root / shot["folder"] / name
    if edit["film"] == "Forge":
        return _image(plate, size)
    bgr = _image(plate, size, 16).astype(np.int32)
    if title["first"] <= frame <= title["last"]:
        bgra = _image(root / title["folder"] / name, size, channels=4).astype(np.int32)
        alpha = bgra[:, :, 3:]
        # Straight alpha in display space. Round only once, after blending the 16-bit plate.
        total = bgr * (255 - alpha) + bgra[:, :, :3] * alpha * 257
        return ((total + 32767) // 65535).astype(np.uint8)
    return ((bgr + 128) // 257).astype(np.uint8)


def conform(film: str, cut: str, source: Path, returned: Path) -> dict:
    """Measure every channel. Invalid inventory, format or clock raises ValueError."""
    import cv2
    import numpy as np

    edit = media.plan(film)
    if cut not in ("Original", "Revision") or edit["fps"] != 24:
        raise ValueError("Expected Original or Revision at 24 fps")
    cuts = edit["cuts" if cut == "Original" else "revised"]
    frames = edit["frames"]
    media._check_bundle(source, media._paths(edit))
    media._directory(returned)
    names = [f"{n:04}.png" for n in range(1, frames + 1)]
    if {p.name for p in returned.iterdir()} != {"Mix.wav", *names}:
        raise ValueError("Missing or unexpected return files")
    for name in [*names, "Mix.wav"]:
        info = (returned / name).lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"Expected a regular file without links for {name}")

    bits = 24 if film == "Forge" else 16
    sound = source / "Sound"
    for stem in edit["audio"][1:]:
        media._wav((sound / stem).read_bytes(), frames, bits)
    mix = _pcm(sound / "Mix.wav", frames, bits)
    errors = np.abs(_pcm(returned / "Mix.wav", frames, bits) - mix)
    index = int(errors.argmax())
    pcm = int(errors[index])

    rgb, worst_frame, pixel = 0, None, None
    for frame, name in enumerate(names, 1):
        shot = edit["shots"][bisect_right(cuts, frame) - 1]
        if not shot["first"] <= frame <= shot["last"]:
            raise ValueError(f"Cut outside handles at frame {frame}")
        expected = _reference(edit, source, shot, frame, name)
        actual = _image(returned / name, edit["size"], returned=True)
        diff = cv2.absdiff(expected, actual)
        peak = int(diff.max())
        if peak > rgb:
            rgb, worst_frame = peak, frame
            y, x, channel = np.unravel_index(diff.argmax(), diff.shape)
            pixel = {"x": int(x), "y": int(y), "channel": "BGR"[channel]}

    return {
        "scope": "display-referred PNG/WAV comparison only",
        "film": film,
        "cut": cut,
        "frames": frames,
        "samples_per_channel": len(mix) // 2,
        "max_rgb_error": rgb,
        "worst_frame": worst_frame,
        "worst_pixel": pixel,
        "max_pcm_error": pcm,
        "worst_sample": index // 2 if pcm else None,
        "worst_channel": "LR"[index % 2] if pcm else None,
        "passed": rgb <= 1 and pcm <= 1,
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        if len(args) != 4:
            raise ValueError("Expected Film Original|Revision D R")
        film, cut, source, returned = args
        report = conform(film, cut, Path(source), Path(returned))
    except ImportError:
        report = {"passed": False, "error": "The film extras are required for comparison"}
    except (OSError, ValueError) as exc:
        report = {"passed": False, "error": exc.strerror if isinstance(exc, OSError) else str(exc)}
    print(json.dumps(report))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
