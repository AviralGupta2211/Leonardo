"""Observe byte identities from a trusted, stationary local cut and source map.

Each input path has one role and may recur within that role. This checks the
producer's PCM layout, but cannot establish provenance or decode the delivery.
"""

import hashlib
import os
import re
import stat
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, NamedTuple

_SLUG = re.compile(r"[a-z][a-z0-9_-]{0,47}", re.ASCII)
_FPS = 24
_RATE = 48_000
_INTERVAL = (_RATE // _FPS) * 4  # Two channels, two bytes per sample.
_STILL_LIMIT = 64 << 20
_MOVIE_LIMIT = 512 << 20
_TOTAL_LIMIT = 8 << 30


def _slug(value: str) -> None:
    if type(value) is not str or not _SLUG.fullmatch(value):
        raise ValueError("invalid cut identifier")


def _path(value: Path) -> None:
    if (
        type(value) is not type(Path())
        or value.anchor != os.sep
        or not value.name
        or os.pardir in value.parts
    ):
        raise ValueError("expected an absolute physical file path")


class _Stamp(NamedTuple):
    identity: tuple[int, int]
    size: int
    mtime_ns: int
    ctime_ns: int


def _stamp(info: os.stat_result) -> _Stamp:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a singly linked regular file")
    return _Stamp((info.st_dev, info.st_ino), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def _entry(path: Path) -> Iterator[tuple[int, _Stamp]]:
    """Walk from the root without following links, keeping the parent open."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = child
        yield parent, _stamp(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
    finally:
        os.close(parent)


def _census(limits: dict[Path, int]) -> dict[Path, _Stamp]:
    stamps = {}
    identities = set()
    remaining = _TOTAL_LIMIT
    for path, limit in limits.items():
        with _entry(path) as (_, stamp):
            if stamp.identity in identities:
                raise ValueError("multiple names for one file")
            if not 0 < stamp.size <= min(limit, remaining):
                raise ValueError("input outside byte limits")
            remaining -= stamp.size
            identities.add(stamp.identity)
            stamps[path] = stamp
    return stamps


@contextmanager
def _reader(path: Path, expected: _Stamp) -> Iterator[BinaryIO]:
    with _entry(path) as (parent, current):
        if current != expected:
            raise ValueError("input changed before open")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path.name, flags, dir_fd=parent), "rb") as stream:
            if _stamp(os.fstat(stream.fileno())) != expected:
                raise ValueError("input changed before read")
            yield stream
            if stream.read(1) or _stamp(os.fstat(stream.fileno())) != expected:
                raise ValueError("input changed during read")


def _digest(stream: BinaryIO, size: int) -> str:
    digest = hashlib.sha256()
    while size:
        block = stream.read(min(size, 1 << 20))
        if not block:
            raise ValueError("truncated input")
        digest.update(block)
        size -= len(block)
    return digest.hexdigest()


def _intervals(stream: BinaryIO, count: int) -> list[str]:
    size = count * _INTERVAL
    # Accept exactly the standard 44-byte header emitted by the wave producer.
    header = struct.pack(
        "<4sI8sIHHIIHH4sI",
        b"RIFF",
        size + 36,
        b"WAVEfmt ",
        16,
        1,
        2,
        _RATE,
        _RATE * 4,
        4,
        16,
        b"data",
        size,
    )
    if stream.read(len(header)) != header:
        raise ValueError("expected canonical stereo PCM16 at the cut length")
    return [_digest(stream, _INTERVAL) for _ in range(count)]


def _observe(
    movie: Path, mix: Path, assets: set[Path], pictures: set[Path], count: int
) -> tuple[dict[Path, str], list[str]]:
    if movie == mix or assets & pictures or {movie, mix} & (assets | pictures):
        raise ValueError("each physical input must have one role")
    limits = {mix: 44 + count * _INTERVAL, movie: _MOVIE_LIMIT}
    limits.update(dict.fromkeys(assets | pictures, _STILL_LIMIT))
    before = _census(limits)
    if before[mix].size != limits[mix]:
        raise ValueError("mix length does not match cut")

    with _reader(mix, before[mix]) as stream:
        sounds = _intervals(stream, count)
    hashes = {}
    for path, stamp in before.items():
        if path != mix:
            with _reader(path, stamp) as stream:
                hashes[path] = _digest(stream, stamp.size)
    if _census(limits) != before:
        raise ValueError("input changed during capture")
    return hashes, sounds


def capture(
    show: str,
    cut: str,
    movie: Path,
    mix: Path,
    exposures: list[tuple[str, int, Path, Path]],
) -> dict:
    """Index (roll, source frame, plate, finished still) in timeline order."""
    _slug(show)
    _slug(cut)
    _path(movie)
    _path(mix)
    if type(exposures) is not list or not 1 <= len(exposures) <= 1440:
        raise ValueError("invalid exposure count")
    slots = exposures.copy()
    assets, pictures = set(), set()
    for slot in slots:
        if type(slot) is not tuple or len(slot) != 4:
            raise ValueError("invalid exposure")
        roll, frame, asset, picture = slot
        _slug(roll)
        if type(frame) is not int or not 1 <= frame <= 99_999_999:
            raise ValueError("invalid source frame")
        _path(asset)
        _path(picture)
        assets.add(asset)
        pictures.add(picture)

    try:
        hashes, sounds = _observe(movie, mix, assets, pictures, len(slots))
    except (OSError, NotImplementedError):
        raise ValueError("cannot read physical input") from None

    rows = []
    sources = {}
    for (roll, frame, asset, picture), sound in zip(slots, sounds, strict=True):
        if sources.setdefault((roll, frame), hashes[asset]) != hashes[asset]:
            raise ValueError("inconsistent source for repeated roll and frame")
        rows.append(
            {
                "roll": roll,
                "frame": frame,
                "asset": hashes[asset],
                "picture": hashes[picture],
                "sound": sound,
            }
        )
    return {
        "version": 1,
        "show": show,
        "cut": cut,
        "delivery": hashes[movie],
        "fps": _FPS,
        "rate": _RATE,
        "rows": rows,
    }
