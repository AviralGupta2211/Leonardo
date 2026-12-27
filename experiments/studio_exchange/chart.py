"""Synthetic premultiplied scene-linear Rec.709 EXR rehearsal. No LUT or view transform.

Top-left origin. At y=150, x=0,160,319 sample alpha 0, 1/2, 1 respectively.
At (319,0) opaque white is 4.0. Compare all channels against the analytic chart.
"""

import argparse
import hashlib
import json
import math
import stat
import struct
import subprocess
from pathlib import Path

WIDTH, HEIGHT = 320, 180
LIMIT = 0.0025


def source():
    """Return RGBA in row, column, channel order."""
    import numpy as np

    card = np.ones((HEIGHT, WIDTH, 4))
    gray = [0, 0.02, 0.09, 0.18, 0.25, 0.5, 0.75, 1, 2, 4]
    card[:60, :, :3] = np.repeat(gray, 32)[:, None]
    colors = [(0.8, 0.1, 0.05), (0.1, 0.7, 0.3), (0.25, 0.5, 3), (2, 1.5, 0.1)]
    card[60:120, :, :3] = np.repeat(colors, 80, axis=0)
    y, x = np.ogrid[120:HEIGHT, :WIDTH]
    alpha = np.clip(0.5 + ((x - 160) - (y - 150)) / 128, 0, 1)
    card[120:] = alpha[..., None] * (1.5, 0.5, 0.125, 1)
    return card


def _ffmpeg(data, options):
    cmd = ["ffmpeg", "-v", "error", "-xerror", "-noauto_conversion_filters"]
    cmd += ["-protocol_whitelist", "file,pipe", *options.split(), "pipe:1"]
    run = subprocess.run(cmd, input=data, capture_output=True, timeout=10, check=True)
    if run.stderr:
        raise ValueError("EXR codec error")
    return run.stdout


def _layout(data):
    # A decoder can silently pad a short last scanline. Require a complete, single
    # scanline image and check its offset table before handing the bytes to FFmpeg.
    if data[:4] != b"v/1\x01" or struct.unpack_from("<I", data, 4)[0] not in (2, 0x402):
        raise ValueError("Expected a single scanline EXR")
    pos, fields = 8, {}
    while data[pos]:
        end = data.index(0, pos)
        key = data[pos:end]
        pos = data.index(0, end + 1) + 1
        size = struct.unpack_from("<I", data, pos)[0]
        if key in fields:
            raise ValueError("Duplicate EXR attribute")
        fields[key] = data[pos + 4 : pos + 4 + size]
        pos += 4 + size
    bounds = struct.pack("<4i", 0, 0, WIDTH - 1, HEIGHT - 1)
    if fields[b"dataWindow"] != bounds or fields[b"displayWindow"] != bounds:
        raise ValueError("Expected a full 320x180 image")
    if fields[b"lineOrder"] not in (b"\x00", b"\x01"):
        raise ValueError("Invalid scanline order")
    if len(fields[b"screenWindowCenter"]) != 8 or len(fields[b"screenWindowWidth"]) != 4:
        raise ValueError("Invalid EXR screen window")
    channels = fields[b"channels"]
    entries = list(struct.iter_unpack("<2sI4xII", channels[:-1]))
    depth = entries[0][1]
    names = b"ABGR" if len(entries) == 4 else b"BGR"
    expected = [(bytes((name, 0)), depth, 1, 1) for name in names]
    if channels[-1] or entries != expected or depth not in (1, 2):
        raise ValueError("Expected half or float RGB(A)")

    (compression,) = fields[b"compression"]
    # Scanlines per chunk by OpenEXR compression ID, from NONE through DWAB.
    rows = (1, 1, 1, 16, 32, 16, 32, 32, 32, 256)[compression]
    count = math.ceil(HEIGHT / rows)
    offsets = struct.unpack_from(f"<{count}Q", data, pos + 1)
    pos += 1 + count * 8
    for _ in offsets:
        y, size = struct.unpack_from("<II", data, pos)
        if y % rows or offsets[y // rows] != pos or not size:
            raise ValueError("Invalid EXR chunk")
        if compression == 0 and size != WIDTH * len(names) * depth * 2:
            raise ValueError("Short or padded scanline")
        pos += 8 + size
    if pos != len(data):
        raise ValueError("Incomplete or trailing EXR data")
    return len(names), depth * 2


def _read(path, *, expected_sha256=None):
    import numpy as np

    info = path.lstat()
    if path.parent.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected a local regular file")
    if not 0 < info.st_size < 2_000_000:
        raise ValueError("Invalid chart size")
    data = path.read_bytes()
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("Original chart digest mismatch")
    channels, sample_bytes = _layout(data)
    if path.name == "Card.exr" and (channels, sample_bytes) != (4, 2):
        raise ValueError("Expected a half RGBA card")
    # Preserve native planes. Forced half-to-float conversion can clip HDR.
    fmt = ("gbrapf" if channels == 4 else "gbrpf") + f"{sample_bytes * 8}le"
    raw = _ffmpeg(
        data, f"-f exr_pipe -frame_size {len(data)} -i pipe:0 -pix_fmt +{fmt} -f rawvideo"
    )
    planes = np.frombuffer(raw, f"<f{sample_bytes}").reshape(channels, HEIGHT, WIDTH)
    return planes[[2, 0, 1, 3][:channels]].transpose(1, 2, 0)


def _measure(references, read):
    """Null marks missing, malformed, nonfinite or undecodable files."""
    maxima = {}
    for name, target in references.items():
        try:
            actual = read(name)
            error = float(abs(actual - target[..., : actual.shape[2]]).max())
            maxima[name] = error if math.isfinite(error) else None
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            struct.error,
            subprocess.SubprocessError,
        ):
            maxima[name] = None
    passed = all(e is not None and e <= LIMIT for e in maxima.values())
    return {"pixels": WIDTH * HEIGHT, "max_abs": maxima, "passed": passed}


def create(folder):
    card = source()
    raw = card.transpose(2, 0, 1)[[1, 2, 0, 3]].astype("<f4").tobytes()
    data = _ffmpeg(
        raw,
        "-f rawvideo -pix_fmt gbrapf32le -alpha_mode premultiplied "
        "-s 320x180 -framerate 24 -i pipe:0 -vf setsar=1 -frames:v 1 "
        "-c:v exr -format half -f image2pipe",
    )
    folder = Path(folder)
    folder.mkdir(mode=0o700)
    with (folder / "Card.exr").open("xb") as file:
        file.write(data)
    return _measure({"Card.exr": card}, lambda name: _read(folder / name))


def _references():
    """Derive both opaque composites independently of the decoded Card.exr."""
    card = source()
    black = card.copy()
    black[..., 3] = 1
    white = black.copy()
    white[..., :3] += 1 - card[..., 3:]
    return {"Card.exr": card, "Black.exr": black, "White.exr": white}


def check(folder):
    return _measure(_references(), lambda name: _read(Path(folder) / name))


def native(original, expected_card_sha256, returned):
    """Check a separate full-float return. The files cannot identify the producing host."""
    from . import media

    original, returned = Path(original), Path(returned)
    media._directory(original)
    media._directory(returned)
    resolved = returned.resolve()
    if any(path.samefile(original) for path in (resolved, *resolved.parents)):
        raise ValueError("Keep returns outside the original chart directory")
    if not expected_card_sha256:
        raise ValueError("Expected a known Card.exr SHA-256")
    composites = {"Black.exr", "White.exr"}
    if {path.name for path in returned.iterdir()} != composites:
        raise ValueError("Expected exactly Black.exr and White.exr")

    references = _references()
    bits = dict.fromkeys(references)

    def read(name):
        if name == "Card.exr":
            image = _read(original / name, expected_sha256=expected_card_sha256)
        else:
            image = _read(returned / name)
        bits[name] = image.dtype.itemsize * 8
        return image

    report = _measure(references, read)
    report["scope"] = "EXR comparison only. Producing application unverified."
    report["card_sha256"] = expected_card_sha256 if bits["Card.exr"] is not None else None
    report["channel_bits"] = bits
    report["passed"] = report["passed"] and all(bits[name] == 32 for name in composites)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("create", "check"):
        commands.add_parser(action).add_argument("folder", type=Path)
    returns = commands.add_parser("native", help=native.__doc__)
    returns.add_argument("original_chart_dir", type=Path)
    returns.add_argument("expected_card_sha256")
    returns.add_argument("return_folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "native":
            result = native(args.original_chart_dir, args.expected_card_sha256, args.return_folder)
        else:
            result = (create if args.action == "create" else check)(args.folder)
    except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
        result = {"passed": False, "error": type(exc).__name__}
    print(json.dumps(result, allow_nan=False))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
