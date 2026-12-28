"""Read a trusted, digest-pinned full-float RGBA plate. No colour conversion.

Only for known local renders. A digest checks identity, not the safety of the
file, the application used or the association and colour space. Require an
existing canonical source path and a new destination in a trusted directory.
"""

import argparse
import hashlib
import json
import stat
import struct
from pathlib import Path

import numpy as np

from experiments.studio_exchange.chart import _ffmpeg

from . import crop


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, expected, limit):
    path = Path(path)
    info = path.lstat()
    if (
        path.absolute() != path.resolve(strict=True)
        or not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or not 0 < info.st_size <= limit
    ):
        raise ValueError("expected bounded local regular file")
    data = path.read_bytes()
    if len(data) != info.st_size or digest(data) != expected:
        raise ValueError("input digest mismatch")
    return data


def layout(data):
    # This strict subset covers local Cycles ZIP and FFmpeg uncompressed returns.
    if data[:8] not in (b"v/1\1\2\0\0\0", b"v/1\1\2\4\0\0"):
        raise ValueError("expected scanline EXR")
    pos, fields = 8, {}
    while data[pos]:
        end = data.index(0, pos)
        name = data[pos:end]
        pos = data.index(0, end + 1) + 1
        size = struct.unpack_from("<I", data, pos)[0]
        if name in fields or pos + 4 + size > 65536:
            raise ValueError("invalid EXR attributes")
        fields[name] = data[pos + 4 : pos + 4 + size]
        pos += 4 + size
    left, top, x, y = struct.unpack("<4i", fields[b"dataWindow"])
    w, h = x + 1, y + 1
    crop.check_size(w, h)
    channel = b"".join(struct.pack("<BxI4xII", k, 2, 1, 1) for k in b"ABGR")
    if (
        left
        or top
        or fields[b"displayWindow"] != fields[b"dataWindow"]
        or fields[b"pixelAspectRatio"] != struct.pack("<f", 1)
        or fields[b"channels"] != channel + b"\0"
        or fields[b"lineOrder"] != b"\0"
    ):
        raise ValueError("expected full window, square pixels and float ABGR")
    rows = {b"\x00": 1, b"\x03": 16}[fields[b"compression"]]
    count = (h + rows - 1) // rows
    offsets = struct.unpack_from(f"<{count}Q", data, pos + 1)
    pos += 1 + count * 8
    for k, p in enumerate(offsets):
        y, n = struct.unpack_from("<II", data, pos)
        block = 16 * w * min(rows, h - y)
        if p != pos or y != k * rows or not 0 < n <= block or (rows == 1 and n != block):
            raise ValueError("invalid scanline block")
        pos += 8 + n
    if pos != len(data):
        raise ValueError("truncated or padded EXR")
    return w, h


def decode(data):
    try:
        w, h = layout(data)
    except (IndexError, KeyError, struct.error) as exc:
        raise ValueError("invalid or unsupported EXR") from exc
    raw = _ffmpeg(
        data, f"-f exr_pipe -frame_size {len(data)} -i pipe:0 -pix_fmt +gbrapf32le -f rawvideo"
    )
    planes = np.frombuffer(raw, "<f4").reshape(4, h, w)
    img = np.array(planes[[2, 0, 1, 3]].transpose(1, 2, 0), dtype=np.float32, order="C")
    return crop.validate(img)


def read(file, expected):
    return decode(pinned(file, expected, 18 * crop.MAX_PIXELS + 65536))


def encode(image):
    crop.validate(image)
    h, w = image.shape[:2]
    raw = image.transpose(2, 0, 1)[[1, 2, 0, 3]].astype("<f4").tobytes()
    data = _ffmpeg(
        raw,
        "-f rawvideo -pix_fmt gbrapf32le -alpha_mode premultiplied "
        f"-s {w}x{h} -framerate 24 -i pipe:0 -vf setsar=1 -frames:v 1 "
        "-c:v exr -format float -compression none -f image2pipe",
    )
    if not np.array_equal(image, decode(data)):
        raise ValueError("unexpected round-trip change")
    return data


def rounding(array):
    """Keep raw metrics intact. Repair only float32 summation overcoverage on export."""
    a = array[:, :, 3]
    mask = a > 1
    if a.max() > 1 + 2 * float(np.finfo("f").eps):
        raise ValueError("alpha excursion larger than summation tolerance")
    # Scale all four channels together to preserve the foreground colour.
    array[mask] = array[mask] / a[mask, None]
    return int(mask.sum())


def transfer(engine, source, expected, destination, left, top, width, height, mode):
    if mode not in ("continuous", "sharp"):
        raise ValueError("no signed filters in deliverables")
    original = read(source, expected)
    result = engine.crop(original, left, top, width, height, mode)
    count = rounding(result)
    data = encode(result)
    path = Path(destination)
    if path.suffix != ".exr" or path.parent.absolute() != path.parent.resolve(strict=True):
        raise ValueError("expected a new .exr in a local directory")
    with path.open("xb") as handle:
        handle.write(data)
    actual = digest(data)
    pinned(path, actual, len(data))
    return {
        "input_sha256": expected,
        "output_sha256": actual,
        "kernel": digest(crop.SOURCE.read_bytes()),
        "crop": [left, top, width, height],
        "mode": mode,
        "rounded_pixels": count,
        "format": "float32 RGBA, associated linear samples, no original metadata retained",
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("expected_sha256")
    p.add_argument("new_output", type=Path)
    p.add_argument("left", type=float)
    p.add_argument("top", type=float)
    p.add_argument("width", type=int)
    p.add_argument("height", type=int)
    p.add_argument(
        "--box-opaque",
        action="store_true",
        help="opt in only on resolved opaque box-filtered edges",
    )
    args = p.parse_args(argv)
    with crop.compiler() as engine:
        result = transfer(
            engine,
            args.source,
            args.expected_sha256,
            args.new_output,
            args.left,
            args.top,
            args.width,
            args.height,
            "sharp" if args.box_opaque else "continuous",
        )
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
