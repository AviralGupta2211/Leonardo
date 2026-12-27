"""Fixed shot exchanges for two trusted productions. The caller owns staging and publication."""

import hashlib
import io
import json
import re
import stat
import struct
import zlib
from pathlib import Path

from PIL import Image


def plan(film: str) -> dict:
    """Return a fresh edit plan. All ranges include both endpoints and shot handles."""
    if film == "Forge":
        shots = [("Survey", 1, 39), ("Contact", 37, 72), ("Drive", 73, 96)]
        cuts, revised = [1, 37, 73], [1, 40, 73]
        title = None
        audio = ["Mix", "Bearings", "Mesh"]
    elif film == "Iris":
        shots = [
            ("Signature", 1, 64),
            ("Focus", 57, 136),
            ("Pupil", 129, 208),
            ("Lock", 201, 280),
            ("Portrait", 273, 360),
        ]
        cuts, revised = [1, 61, 133, 205, 277], [1, 65, 133, 205, 277]
        title = {"name": "Titles", "folder": "Titles", "first": 277, "last": 360}
        audio = ["Mix", "Air", "Focus", "Blades", "Mount", "Contacts"]
    else:
        raise ValueError("Expected Forge or Iris")
    return {
        "film": film,
        "size": [1920, 1080],
        "fps": 24,
        "frames": shots[-1][2],
        "shots": [
            {"name": name, "folder": f"Shots/{i:02}", "first": start, "last": end}
            for i, (name, start, end) in enumerate(shots, 1)
        ],
        "cuts": cuts,
        "revised": revised,
        "title": title,
        "audio": [name + ".wav" for name in audio],
    }


def _paths(edit):
    """Only the fixed plan supplies paths. Receipts can attest to bytes, never select files."""
    forge = edit["film"] == "Forge"
    paths = {}

    def sequence(shot, original):
        for frame in range(shot["first"], shot["last"] + 1):
            name = f"{frame:04}.png"
            paths[Path(shot["folder"]) / name] = original / name

    for index, shot in enumerate(edit["shots"], 1):
        sequence(shot, Path("Studio") / shot["name"] if forge else Path(f"Plates/{index:02}"))
    if edit["title"]:
        sequence(edit["title"], Path("Overlays"))
    for name in edit["audio"]:
        paths[Path("Sound") / name] = Path("Show" if forge else "Audio") / name
    return paths


def _directory(root):
    path = root.absolute()
    if any(p.is_symlink() for p in (*path.parents, path)) or not path.is_dir():
        raise ValueError("Expected a directory without links")


def _inventory(root, folders):
    files, directories = set(), set()

    def walk(folder):
        for path in folder.iterdir():
            info = path.lstat()
            directory = stat.S_ISDIR(info.st_mode)
            if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                raise ValueError(f"Link or special file: {path.relative_to(root)}")
            if folder == root and path.name not in folders:
                continue
            relative = path.relative_to(root)
            if directory:
                directories.add(relative)
                walk(path)
            else:
                files.add(relative)

    _directory(root)
    walk(root)
    return files, directories


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate receipt key")
    return result


def _receipt(path):
    row = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(row, dict) or not row:
        raise ValueError("Expected a nonempty receipt object")
    return row


def _sha(row):
    value = row.get("sha256") if isinstance(row, dict) else None
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Invalid receipt SHA-256")
    return value


def _proofs(source, film, originals):
    receipts = {Path("Studio/frames.json")}
    if film == "Iris":
        receipts = {Path("scene.json")}
        receipts.update(p.with_suffix(".json") for p in originals if p.parts[0] == "Plates")
    required = originals | receipts
    entries, _ = _inventory(source, {p.parts[0] for p in required})
    if required - entries or any(
        p.stem.isdecimal() and p.suffix.lower() in (".png", ".json") for p in entries - required
    ):
        raise ValueError("Incomplete media or unexpected numbered frames")
    if film == "Forge":
        frames = _receipt(source / "Studio/frames.json").get("frames")
        names = {p.relative_to("Studio").as_posix(): p for p in originals if p.suffix == ".png"}
        if not isinstance(frames, dict) or frames.keys() != names.keys():
            raise ValueError("Unexpected Forge frame inventory")
        return {path: _sha(frames[key]) for key, path in names.items()}

    scene = _sha(_receipt(source / "scene.json"))
    proofs = {}
    for path in originals:
        if path.parts[0] != "Plates":
            continue
        row = _receipt(source / path.with_suffix(".json"))
        for field, number in (("shot", int(path.parent.name)), ("frame", int(path.stem))):
            if type(row.get(field)) is not int or row[field] != number:
                raise ValueError(f"Wrong {field} for {path}")
        if row.get("scene") != scene:
            raise ValueError(f"Wrong scene for {path}")
        proofs[path] = _sha(row)
    return proofs


def _png(data, size, depth, color):
    # Pillow exposes both 8- and 16-bit truecolor PNGs as RGB. Inspect the encoded IHDR.
    header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sIIBBxx", 13, b"IHDR", *size, depth, color)
    if not data.startswith(header) or len(data) < 45 or data[28] > 1:
        raise ValueError("Wrong PNG dimensions, format or incomplete PNG")
    # A decoder may return the last pixel before reading a truncated zlib trailer.
    offset, chunks = 33, []
    while offset + 12 < len(data):
        length, tag = struct.unpack_from(">I4s", data, offset)
        if tag == b"IDAT":
            chunks.append(memoryview(data)[offset + 8 : offset + 8 + length])
        elif tag in (b"IHDR", b"IEND", b"acTL", b"tRNS"):
            raise ValueError("Unexpected PNG chunk")
        offset += length + 12
    if not chunks or data[offset:] != b"\0\0\0\0IEND\xae\x42\x60\x82":
        raise ValueError("Incomplete PNG")
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            image.verify()  # chunk checksums
        stream = zlib.decompressobj()
        stride = size[0] * (3 if color == 2 else 4) * (depth // 8) + 1
        # Adam7 interlacing adds filter bytes for multiple passes.
        pixels = stream.decompress(b"".join(chunks), (stride + 1) * size[1] + 8)
        if not stream.eof or stream.unused_data:
            raise ValueError("Incomplete or excess PNG image data")
        if data[28]:
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                image.load()
        elif len(pixels) != stride * size[1] or max(pixels[::stride]) > 4:
            raise ValueError("Invalid PNG scanlines")
    except (OSError, SyntaxError, zlib.error) as error:
        raise ValueError("Corrupt PNG") from error


def _wav(data, frames, bits):
    # FFmpeg writes 24-bit PCM as WAVE_FORMAT_EXTENSIBLE, unsupported by wave on Python 3.11.
    align = 2 * (bits // 8)
    fields = struct.pack("<HIIHH", 2, 48000, 48000 * align, align, bits)
    pcm = b"\x01\x00" + fields
    guid = bytes.fromhex("01000000 0000 1000 8000 00aa00389b71")
    formats = {pcm, pcm + b"\0\0"}
    for mask in (0, 3):
        formats.add(b"\xfe\xff" + fields + struct.pack("<HHI", 22, bits, mask) + guid)
    if len(data) < 12 or data[:12] != struct.pack("<4sI4s", b"RIFF", len(data) - 8, b"WAVE"):
        raise ValueError("Invalid RIFF length or type")
    offset, fmt, samples = 12, None, None
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError("Truncated WAV chunk")
        key, length = struct.unpack_from("<4sI", data, offset)
        start = offset + 8
        offset = start + length + (length & 1)
        if offset > len(data):
            raise ValueError("Truncated WAV payload")
        if key == b"fmt ":
            if fmt is not None:
                raise ValueError("Duplicate WAV format")
            fmt = data[start : start + length]
        if key == b"data":
            if fmt is None or samples is not None:
                raise ValueError("Misplaced WAV data")
            samples = length
    if fmt not in formats or samples != frames * 2000 * align:
        raise ValueError("Wrong PCM format or sample count")


def _media(path, data, edit, expected=None):
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError(f"SHA-256 mismatch for {path}")
    forge = edit["film"] == "Forge"
    if path.suffix == ".wav":
        _wav(data, edit["frames"], 24 if forge else 16)
    elif path.parent.name == "Titles":
        _png(data, edit["size"], 8, 6)
    else:
        _png(data, edit["size"], 8 if forge else 16, 2)
    return digest


def _folders(paths):
    return {p for path in paths for p in path.parents if p != Path(".")}


def _check_bundle(dest, paths):
    if _inventory(dest, {"Shots", "Titles", "Sound"}) != (set(paths), _folders(paths)):
        raise ValueError("Missing or unexpected bundle media")


def transfer(source: Path, dest: Path, film: str) -> dict:
    """Copy into an existing empty private directory. Discard the stage on any failure."""
    edit = plan(film)
    _directory(dest)
    if dest.stat().st_mode & 0o077 or any(dest.iterdir()):
        raise ValueError("Expected an empty private staging directory")
    paths = _paths(edit)
    proofs = _proofs(source, film, set(paths.values()))
    for folder in sorted(_folders(paths)):
        (dest / folder).mkdir(mode=0o700)
    hashes = {}
    for path, original in sorted(paths.items()):
        data = (source / original).read_bytes()
        digest = _media(path, data, edit, proofs.get(original))
        with (dest / path).open("x+b") as output:
            output.write(data)
            output.seek(0)
            if hashlib.file_digest(output, "sha256").hexdigest() != digest:
                raise ValueError(f"Copy mismatch for {path}")
        hashes[path.as_posix()] = digest
    _check_bundle(dest, paths)
    return hashes


def verify(dest: Path, film: str) -> dict:
    """Revalidate staged media and return fresh hashes for comparison with the package."""
    edit = plan(film)
    paths = _paths(edit)
    _check_bundle(dest, paths)
    return {p.as_posix(): _media(p, (dest / p).read_bytes(), edit) for p in sorted(paths)}
