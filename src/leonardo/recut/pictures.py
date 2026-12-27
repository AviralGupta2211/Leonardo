"""Offline pictures for a validated plan whose source hashes the caller has verified."""

from hashlib import sha256
from pathlib import Path
from struct import unpack_from
from zlib import crc32


def _film():
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("Recut pictures require the leonardo[film] extras") from exc
    return cv2, np


def _decode(data: bytes, size: list[int], name: str, *, title: bool = False):
    cv2, np = _film()
    if len(data) < 33 or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError(f"Invalid PNG header in {name}")
    width, height, bits, color = unpack_from(">IIBB", data, 16)
    formats = {(8, 6)} if title else {(8, 2), (16, 2)}
    if (width, height) != tuple(size) or (bits, color) not in formats:
        raise ValueError(f"Unexpected PNG size or color format in {name}")

    # A decoder may return a still from an animation or accept a missing end chunk.
    view = memoryview(data)
    pos = 8
    while pos + 12 <= len(data):
        length, kind = unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        if kind in (b"acTL", b"fcTL", b"fdAT", b"tRNS"):
            raise ValueError(f"Unsupported PNG chunk in {name}")
        if end + 4 > len(data) or crc32(view[pos + 4 : end]) != unpack_from(">I", data, end)[0]:
            raise ValueError(f"Corrupt PNG chunk in {name}")
        pos = end + 4
        if kind == b"IEND":
            if length or pos != len(data):
                raise ValueError(f"Invalid PNG ending in {name}")
            break
    else:
        raise ValueError(f"Truncated PNG in {name}")

    try:
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    except cv2.error as exc:
        raise ValueError(f"Cannot decode {name}") from exc
    shape = (height, width, 4 if title else 3)
    dtype = np.uint8 if bits == 8 else np.uint16
    if image is None or image.shape != shape or image.dtype != dtype:
        raise ValueError(f"Invalid decoded picture in {name}")
    return image


def _source(root, name, expected):
    if expected is None:  # Direct tests use isolated fixtures.
        return (root / name).read_bytes()
    from .inputs import payload

    return payload(root, name, expected)


def suspect(root: Path, plan: dict, *, expected=None) -> list[dict]:
    """Scan each shot's entire source range, including unused handles."""
    _, np = _film()
    findings = []
    for index, shot in enumerate(plan["shots"], 1):
        previous = None
        for frame in range(shot["first"], shot["last"] + 1):
            name = f"Shots/{index:02}/{frame:04}.png"
            image = _decode(_source(root, name, expected), plan["size"], name)
            kind = None
            if not image.any():
                kind = "black"
            elif (
                previous is not None
                and previous.dtype == image.dtype
                and np.array_equal(previous, image)
            ):
                kind = "repeat"
            if kind:
                findings.append({"shot": index, "frame": frame, "kind": kind})
            previous = image
    return findings


def _spans(plan: dict, starts: list[int]) -> list[tuple[int, int]]:
    if (
        not isinstance(starts, list)
        or not starts
        or len(starts) != len(plan["shots"])
        or any(type(start) is not int for start in starts)
        or starts[0] != 1
    ):
        raise ValueError("Expected one integer start per shot beginning at frame 1")
    spans = list(zip(starts, starts[1:] + [plan["frames"] + 1], strict=True))
    for index, (start, stop) in enumerate(spans, 1):
        shot = plan["shots"][index - 1]
        if not shot["first"] <= start < stop <= shot["last"] + 1:
            raise ValueError(f"Empty cut or handle spill for shot {index}")
    return spans


def _composite(plate, title) -> None:
    # Both images use OpenCV channel order. Limit uint32 temporaries to a strip.
    scale = 257 if plate.itemsize == 2 else 1
    for top in range(0, len(plate), 128):
        rows = slice(top, top + 128)
        alpha = title[rows, :, 3:].astype("uint32")
        mixed = plate[rows] * (255 - alpha) + title[rows, :, :3] * (scale * alpha)
        plate[rows] = (mixed + 127) // 255


def render(
    root: Path, plan: dict, starts: list[int], folder: Path, *, expected=None
) -> dict[str, str]:
    """Write an exclusive, full-length sequence and hash the verified files."""
    spans = _spans(plan, starts)
    cv2, np = _film()
    size, title = plan["size"], plan["title"]
    folder.mkdir()
    hashes = {}
    for index, (start, stop) in enumerate(spans, 1):
        for frame in range(start, stop):
            name = f"{frame:04}.png"
            source = f"Shots/{index:02}/{name}"
            data = _source(root, source, expected)
            plate = _decode(data, size, source)
            overlay = title is not None and title["first"] <= frame <= title["last"]
            if overlay:
                path = f"Titles/{name}"
                _composite(plate, _decode(_source(root, path, expected), size, path, title=True))
                try:
                    ok, encoded = cv2.imencode(".png", plate)
                except cv2.error as exc:
                    raise ValueError(f"Cannot encode {name}") from exc
                if not ok:
                    raise ValueError(f"Cannot encode {name}")
                data = encoded.tobytes()

            target = folder / name
            with target.open("xb") as output:
                output.write(data)
            written = target.read_bytes()
            if written != data:
                raise ValueError(f"Picture write failed for {name}")
            if overlay:
                check = _decode(written, size, name)
                if check.dtype != plate.dtype or not np.array_equal(check, plate):
                    raise ValueError(f"Composite verification failed for {name}")
            hashes[name] = sha256(written).hexdigest()
    return hashes
