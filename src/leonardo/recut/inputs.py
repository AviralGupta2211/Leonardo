"""Authenticate the edit's local picture and sound inputs before use."""

import hashlib
import json
import os
import re
import stat
import struct
import zlib
from contextlib import ExitStack, contextmanager
from pathlib import Path

_RESERVED = {"shots", "titles", "sound", "plan.json", "manifest.json"}
_PCM = bytes.fromhex("01000000 0000 1000 8000 00aa00389b71")
_MIB = 1 << 20


def _require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def _directory(path, parent=None):
    """Pin each directory, including intermediate components, without following links."""
    try:
        with ExitStack() as stack:
            for part in Path(path).parts or (".",):
                parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                stack.callback(os.close, parent)
            yield parent
    except (OSError, struct.error):
        raise ValueError("Missing or unsafe production input") from None


@contextmanager
def _file(directory, name, limit=128 * _MIB):
    def opener(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)

    with open(name, "rb", opener=opener) as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError(f"Unsafe file or size for {name}")
        yield source, info.st_size


def _relative(name):
    if not isinstance(name, str) or not name.isprintable() or "\\" in name or ":" in name:
        return False
    return all(part not in ("", ".", "..") for part in name.split("/"))


def _read(directory, name, expected, limit=128 * _MIB):
    _require(isinstance(expected, str), f"Missing hash for {name}")
    with _file(directory, name, limit) as (source, size):
        data = source.read(size + 1)
    _require(len(data) == size, f"Size changed for {name}")
    _require(hashlib.sha256(data).hexdigest() == expected, f"Invalid hash for {name}")
    return data


def payload(root: Path, name: str, expected: dict[str, str]) -> bytes:
    """Recheck a required input against the hashes returned by load at the point of use."""
    _require(_relative(name) and name in expected, "Untrusted input name")
    path = root / name
    with _directory(path.parent) as folder:
        return _read(folder, path.name, expected[name])


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def _json(directory, name, expected, limit):
    data = _read(directory, name, expected, limit)
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError(f"Excessive nesting in {name}") from None
    _require(isinstance(value, dict), f"Expected a JSON object in {name}")
    return value


def _label(text):
    return isinstance(text, str) and text.isascii() and text.isprintable() and bool(text.strip())


def _integer(value, maximum):
    return type(value) is int and 1 <= value <= maximum


def _span(shot, folder, frames):
    fields = {"name", "folder", "first", "last"}
    _require(isinstance(shot, dict) and shot.keys() == fields, f"Invalid fields for {folder}")
    first, last = shot["first"], shot["last"]
    _require(shot["folder"] == folder and _label(shot["name"]), f"Invalid shot or title {folder}")
    _require(_integer(last, frames) and _integer(first, last), f"Invalid frame range for {folder}")


def _validate(plan):
    fields = {"film", "size", "fps", "frames", "shots", "cuts", "title", "audio"}
    _require(plan.keys() - {"revised"} == fields, "Invalid Plan.json fields")
    frames, size, shots, cuts = plan["frames"], plan["size"], plan["shots"], plan["cuts"]
    _require(_label(plan["film"]), "Invalid film name")
    _require(type(plan["fps"]) is int and plan["fps"] == 24, "Expected 24 fps")
    _require(_integer(frames, 9999), "Invalid timeline length")
    _require(isinstance(size, list) and len(size) == 2, "Missing canvas dimensions")
    for n, limit in zip(size, (4096, 2160)):
        _require(_integer(n, limit) and n % 2 == 0, "Invalid canvas size")
    _require(isinstance(shots, list) and 1 <= len(shots) <= 99, "Expected 1 to 99 shots")
    _require(isinstance(cuts, list) and len(cuts) == len(shots), "Expected one cut per shot")
    _require(cuts[0] == 1 and all(_integer(c, frames) for c in cuts), "Invalid cut list")
    for i, (shot, start, stop) in enumerate(zip(shots, cuts, cuts[1:] + [frames + 1]), 1):
        _span(shot, f"Shots/{i:02}", frames)
        _require(shot["first"] <= start < stop <= shot["last"] + 1, f"Cut outside shot {i}")
    if plan["title"] is not None:
        _span(plan["title"], "Titles", frames)
    audio = plan["audio"]
    _require(isinstance(audio, list) and audio and audio[0] == "Mix.wav", "Expected Mix.wav first")
    for name in audio:
        _require(_label(name) and re.fullmatch(r"[^./\\:][^/\\:]*\.wav", name), "Invalid WAV name")
    _require(len(set(audio)) == len(audio), "Duplicate WAV name")


def _png(source, length, size, title):
    if length < 33 or source.read(16) != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError("Invalid PNG signature or IHDR")
    header = source.read(13)
    width, height, depth, color, compression, filters, interlace = struct.unpack(">IIBBBBB", header)
    _require(source.read(4) == struct.pack(">I", zlib.crc32(b"IHDR" + header)), "Bad IHDR CRC")
    _require([width, height] == size, "PNG dimensions differ from plan")
    _require(compression == filters == 0 and interlace <= 1, "Invalid IHDR")
    formats = {(8, 6)} if title else {(8, 2), (16, 2)}
    _require((depth, color) in formats, "Invalid PNG color type or depth")
    pixels = False
    while source.tell() + 12 <= length:
        count, tag = struct.unpack(">I4s", source.read(8))
        if tag in (b"acTL", b"fcTL", b"fdAT", b"IHDR", b"tRNS"):
            raise ValueError("Unexpected animation, header or transparency in PNG")
        if tag == b"IEND":
            if pixels and count == 0 and source.tell() + 4 == length:
                return depth
            break
        pixels |= tag == b"IDAT" and count > 0
        source.seek(count + 4, os.SEEK_CUR)
    raise ValueError("Incomplete PNG")


def _wav(source, length, frames):
    _require(_integer(frames, 9999) and length >= 12, "Invalid WAV duration or header")
    if source.read(12) != struct.pack("<4sI4s", b"RIFF", length - 8, b"WAVE"):
        raise ValueError("Invalid RIFF/WAVE header")
    bits = block = offset = 0
    while source.tell() + 8 <= length:
        tag, count = struct.unpack("<4sI", source.read(8))
        end = source.tell() + count + (count & 1)
        _require(end <= length, "Truncated WAV chunk")
        if tag == b"fmt ":
            _require(not bits and count in (16, 18, 40), "Invalid WAV format chunk")
            code, channels, hz, rate, block, bits = struct.unpack("<HHIIHH", source.read(16))
            extra = source.read(count - 16)
            if code == 0xFFFE:
                pcm = extra in (struct.pack("<HHI", 22, bits, mask) + _PCM for mask in (0, 3))
            else:
                pcm = code == 1 and extra in (b"", b"\0\0")
            _require(pcm and channels == 2 and bits in (16, 24), "Expected stereo PCM16 or PCM24")
            _require(block == 2 * (bits // 8) and rate == hz * block, "Invalid PCM byte rate")
            _require(hz == 48000, "Expected a 48 kHz sample clock")
        elif tag == b"data":
            if offset or not bits or count != frames * 2000 * block:
                raise ValueError("Invalid WAV sample count or data chunk")
            offset = source.tell()
        source.seek(end)
    _require(offset and source.tell() == length, "Incomplete WAV")
    return bits, offset


def wav_info(path: Path, frames: int) -> tuple[int, int]:
    """Return PCM bit depth and the byte offset of the first stereo sample."""
    with _directory(path.parent) as folder, _file(folder, path.name) as stream:
        return _wav(*stream, frames)


def _inventory(plan, has_titles):
    for shot in plan["shots"] + ([plan["title"]] if plan["title"] else []):
        yield shot["folder"], {f"{n:04}.png" for n in range(shot["first"], shot["last"] + 1)}
    if has_titles and plan["title"] is None:
        yield "Titles", set()
    yield "Sound", set(plan["audio"])


def _inspect(directory, key, digest, plan):
    folder, name = key.rsplit("/", 1)
    with _file(directory, name) as (source, length):
        actual = hashlib.file_digest(source, "sha256").hexdigest()
        _require(actual == digest, f"Invalid hash for {key}")
        source.seek(0)
        if folder == "Sound":
            _wav(source, length, plan["frames"])
        else:
            return _png(source, length, plan["size"], folder == "Titles")


def load(root: Path, expected: str) -> tuple[dict, dict]:
    """Verify the pinned Manifest.json and return the plan and required hashes only."""
    with _directory(root) as base:
        names = {n for n in os.listdir(base) if n.casefold() in _RESERVED}
        if names - {"Titles"} != {"Plan.json", "Manifest.json", "Shots", "Sound"}:
            raise ValueError("Invalid production layout")
        manifest = _json(base, "Manifest.json", expected, 128 * _MIB)
        for name, digest in manifest.items():
            _require(_relative(name), "Invalid manifest name")
            valid = isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest)
            _require(valid, "Invalid manifest digest")
        plan = _json(base, "Plan.json", manifest.get("Plan.json"), _MIB)
        _validate(plan)
        required = {"Plan.json": manifest.pop("Plan.json")}
        with _directory("Shots", base) as shots:
            if set(os.listdir(shots)) != {f"{i:02}" for i in range(1, len(plan["shots"]) + 1)}:
                raise ValueError("Unexpected shot inventory")
        depths = set()
        for folder, files in _inventory(plan, "Titles" in names):
            with _directory(folder, base) as directory:
                if set(os.listdir(directory)) != files:
                    raise ValueError(f"Unexpected file inventory in {folder}")
                for name in sorted(files):
                    key = f"{folder}/{name}"
                    _require(key in manifest, f"Missing hash for {key}")
                    required[key] = manifest.pop(key)
                    bits = _inspect(directory, key, required[key], plan)
                    if folder.startswith("Shots/"):
                        depths.add(bits)
                        _require(len(depths) == 1, "Mixed picture depths")
        if any(k.partition("/")[0].casefold() in _RESERVED for k in manifest):
            raise ValueError("Unexpected media in manifest")
        return plan, required
