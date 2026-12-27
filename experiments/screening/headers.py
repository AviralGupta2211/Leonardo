"""Check simple, unfragmented FFmpeg review exports before trusting normalized timestamps."""

import struct
from fractions import Fraction

_IDENTITY = struct.pack(">9I", 65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)


def _require(ok):
    if not ok:
        raise ValueError("Unsupported MP4 headers, display geometry or presentation clock.")


def _boxes(stream, start, end):
    # Seek over payloads, including mdat. Only visit the few levels we need.
    result = {}
    for _ in range(64):
        if start == end:
            return result
        _require(start + 8 <= end)
        stream.seek(start)
        length, kind = struct.unpack(">I4s", stream.read(8))
        _require(8 <= length <= end - start)
        result.setdefault(kind, []).append((start + 8, start + length))
        start += length
    raise ValueError("Too many MP4 boxes.")


def _one(parent, name):
    spans = parent.get(name, [])
    _require(len(spans) == 1)
    return spans[0]


def _header(stream, boxes, name, length):
    start, end = _one(boxes, name)
    _require(end - start == length)
    stream.seek(start)
    data = stream.read(length)
    _require(len(data) == length and data[0] == 0)  # short movies use version zero
    return data


def _track(stream, boxes, tracks, span, packets):
    tkhd = _header(stream, boxes, b"tkhd", 84)
    number, duration = struct.unpack_from(">I4xI", tkhd, 12)
    _require(number in tracks and duration == span and tkhd[40:76] == _IDENTITY)
    track = tracks.pop(number)
    kind = track["codec_type"]
    video = kind == "video"
    size = (track["width"] << 16, track["height"] << 16) if video else (0, 0)
    _require(struct.unpack_from(">II", tkhd, 76) == size)

    mdia = _boxes(stream, *_one(boxes, b"mdia"))
    mdhd = _header(stream, mdia, b"mdhd", 24)
    scale, raw = struct.unpack_from(">II", mdhd, 12)
    _require(scale and Fraction(1, scale) == Fraction(track["time_base"]))
    length = track["duration_ts"]
    delay = -next(p["dts"] for p in packets if p["codec_type"] == kind)
    _require(delay >= 0)
    if b"edts" in boxes:
        edits = _boxes(stream, *_one(boxes, b"edts"))
        entry = _header(stream, edits, b"elst", 20)
        _require(struct.unpack(">IIIiI", entry) == (0, 1, span, delay, 65536))
    else:
        _require(delay == 0)

    if video:
        _require(raw == length)
    else:
        # AAC media duration can include priming and the whole final coded block.
        full = length + delay
        padded = (full + 1023) // 1024 * 1024
        _require(raw == full or (b"edts" in boxes and raw == padded))


def check(path, probe, frames):
    """Catch contradictory movie, track or edit clocks even if FFprobe hides them."""
    tracks = {int(t["id"], 16): t for t in probe["streams"]}
    with path.open("rb") as stream:
        root = _boxes(stream, 0, path.stat().st_size)
        _require(b"moof" not in root)
        movie = _boxes(stream, *_one(root, b"moov"))
        _require(b"mvex" not in movie and len(movie.get(b"trak", [])) == len(tracks) == 2)
        mvhd = _header(stream, movie, b"mvhd", 100)
        scale, span, rate = struct.unpack_from(">III", mvhd, 12)
        _require(scale and span * 24 == frames * scale and rate == 65536)
        _require(mvhd[36:72] == _IDENTITY)
        for bounds in movie[b"trak"]:
            _track(stream, _boxes(stream, *bounds), tracks, span, probe["packets"])
