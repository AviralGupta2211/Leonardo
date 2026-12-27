"""Small, wholly synthetic productions for the offline input boundary."""

import hashlib
import json
import os
import struct
import zlib
from uuid import UUID

import pytest

from leonardo.recut.inputs import load, payload, wav_info


def _png(depth=8, color=2, width=2, animated=False):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", width, 2, depth, color, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
    if animated:
        data += chunk(b"acTL", struct.pack(">II", 2, 0))
    row = b"\0" + bytes(width * (4 if color == 6 else 3) * (depth // 8))
    return data + chunk(b"IDAT", zlib.compress(row * 2)) + chunk(b"IEND", b"")


def _wav(bits=16, extended=False, frames=4):
    def chunk(tag, data):
        return tag + struct.pack("<I", len(data)) + data + bytes(len(data) % 2)

    width = 2 * bits // 8
    fmt = struct.pack("<HHIIHH", 65534 if extended else 1, 2, 48000, 48000 * width, width, bits)
    if extended:
        fmt += struct.pack("<HHI", 22, bits, 3)
        fmt += UUID("00000001-0000-0010-8000-00aa00389b71").bytes_le
    body = chunk(b"fmt ", fmt) + chunk(b"JUNK", b"odd")
    return chunk(b"RIFF", b"WAVE" + body + chunk(b"data", bytes(frames * 2000 * width)))


def _write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _pin(root, receipt):
    return _write(root / "Manifest.json", json.dumps(receipt).encode())


@pytest.fixture
def package(tmp_path):
    root = tmp_path.resolve()
    plan = {
        "film": "The Last Tram",
        "size": [2, 2],
        "fps": 24,
        "frames": 4,
        "shots": [
            {"name": "Wide", "folder": "Shots/01", "first": 1, "last": 3},
            {"name": "Detail", "folder": "Shots/02", "first": 2, "last": 4},
        ],
        "cuts": [1, 3],
        "title": {"name": "Credit", "folder": "Titles", "first": 2, "last": 2},
        "audio": ["Mix.wav", "Room tone.wav"],
    }
    files = {f"Shots/{s:02}/{n:04}.png": _png() for s in (1, 2) for n in range(s, s + 3)}
    files["Plan.json"] = json.dumps(plan).encode()
    files["Titles/0002.png"] = _png(color=6)
    files["Sound/Mix.wav"] = _wav(24, extended=True)
    files["Sound/Room tone.wav"] = _wav()
    return root, plan, {key: _write(root / key, data) for key, data in files.items()}


def test_required_hashes_only(package):
    root, plan, hashes = package
    (root / "Stage").symlink_to(root, target_is_directory=True)
    extras = {"Stage/ignored.jsx": "0" * 64, "Read me.txt": "1" * 64}
    assert load(root, _pin(root, hashes | extras)) == (plan, hashes)


def test_payload_rechecks_bytes_and_membership(package):
    root, _, hashes = package
    _, expected = load(root, _pin(root, hashes))
    for name in hashes:
        assert payload(root, name, expected) == (root / name).read_bytes()
    with pytest.raises(ValueError, match="Untrusted"):
        payload(root, "Manifest.json", expected)
    key = "Shots/01/0001.png"
    (root / key).write_bytes(_png(16))
    with pytest.raises(ValueError, match="hash"):
        payload(root, key, expected)


@pytest.mark.parametrize(
    "alias",
    [
        "./Plan.json",
        "Shots/../Plan.json",
        "Shots//01/0001.png",
        "C:/Plan.json",
        "Shots\\01\\0001.png",
        "/Plan.json",
        "x\0y",
    ],
)
def test_reject_aliases_even_when_listed(package, alias):
    root, _, hashes = package
    hashes[alias] = hashes["Plan.json"]
    with pytest.raises(ValueError, match="manifest name"):
        load(root, _pin(root, hashes))
    with pytest.raises(ValueError, match="Untrusted"):
        payload(root, alias, hashes)


def test_payload_rejects_oversized_file(package):
    root, _, hashes = package
    with (root / "Plan.json").open("r+b") as source:
        source.truncate((128 << 20) + 1)
    with pytest.raises(ValueError, match="size"):
        payload(root, "Plan.json", hashes)


def test_single_shot_without_title(tmp_path):
    root = tmp_path.resolve()
    plan = {
        "film": "X",
        "size": [2, 2],
        "fps": 24,
        "frames": 1,
        "shots": [{"name": "A", "folder": "Shots/01", "first": 1, "last": 1}],
        "cuts": [1],
        "revised": [1],
        "title": None,
        "audio": ["Mix.wav"],
    }
    hashes = {
        "Plan.json": _write(root / "Plan.json", json.dumps(plan).encode()),
        "Shots/01/0001.png": _write(root / "Shots/01/0001.png", _png(16)),
        "Sound/Mix.wav": _write(root / "Sound/Mix.wav", _wav(frames=1)),
    }
    assert load(root, _pin(root, hashes)) == (plan, hashes)


@pytest.mark.parametrize(
    "name",
    ["Manifest.json", "Plan.json", "Shots/01/0003.png", "Titles/0002.png", "Sound/Room tone.wav"],
)
def test_every_input_is_pinned(package, name):
    root, _, hashes = package
    expected = _pin(root, hashes)
    with (root / name).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="hash"):
        load(root, expected)


@pytest.mark.parametrize("name", ["Plan.json", "Manifest.json"])
def test_duplicate_keys(package, name):
    root, _, hashes = package
    _pin(root, hashes)
    path = root / name
    digest = _write(path, b'{"duplicate":0,"duplicate":1,' + path.read_bytes()[1:])
    if name == "Plan.json":
        digest = _pin(root, hashes | {name: digest})
    with pytest.raises(ValueError, match="Duplicate"):
        load(root, digest)


@pytest.mark.parametrize(
    "name", ["Shots/01/0004.png", "Shots/03", "Titles/extra", "Sound/extra.wav"]
)
@pytest.mark.parametrize("physical", [True, False])
def test_unexpected_members(package, name, physical):
    root, _, hashes = package
    if physical:
        _write(root / name, b"")
    else:
        hashes[name] = "0" * 64
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize("key", ["shots/01/0001.png", "Manifest.json", "Plan.json"])
def test_invalid_receipt(package, key):
    root, _, hashes = package
    hashes[key] = "0" * 64 if key != "Plan.json" else "g" * 64
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize("name", ["Plan.json", "Shots/02/0002.png", "Sound/Mix.wav"])
def test_missing_hash_and_missing_file(package, name):
    root, _, hashes = package
    digest = hashes.pop(name)
    with pytest.raises(ValueError, match="Missing hash"):
        load(root, _pin(root, hashes))
    hashes[name] = digest
    (root / name).rename(root / "moved")
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize(
    "name", ["Manifest.json", "Plan.json", "Shots", "Shots/01", "Titles/0002.png", "Sound/Mix.wav"]
)
def test_reject_links_even_with_identical_bytes(package, name):
    root, _, hashes = package
    expected = _pin(root, hashes)
    path = root / name
    saved = path.rename(root / "saved")
    path.symlink_to(saved, target_is_directory=saved.is_dir())
    with pytest.raises(ValueError):
        load(root, expected)
    if name != "Manifest.json":
        key = "Shots/01/0001.png" if saved.is_dir() else name
        with pytest.raises(ValueError):
            payload(root, key, hashes)


def test_hardlink(package):
    root, _, hashes = package
    os.link(root / "Shots/02/0002.png", root / "alias")
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))
    with pytest.raises(ValueError):
        payload(root, "Shots/02/0002.png", hashes)


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("film", "\n"),
        ("fps", 24.0),
        ("size", [3, 2]),
        ("size", [4098, 2]),
        ("size", [2, 2162]),
        ("size", [2.0, 2]),
        ("frames", True),
        ("frames", 10000),
        ("cuts", [True, 3]),
        ("cuts", [1, 1]),
        ("cuts", [1, 3.0]),
        ("cuts", [2, 3]),
        ("shots", []),
        ("audio", ["Mix.wav", "../x.wav"]),
        ("audio", ["Mix.wav"] * 2),
        ("audio", ["Room tone.wav", "Mix.wav"]),
        ("extra", 0),
    ],
)
def test_invalid_plan(package, key, bad):
    root, plan, hashes = package
    plan[key] = bad
    hashes["Plan.json"] = _write(root / "Plan.json", json.dumps(plan).encode())
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize(
    ("index", "changes"),
    [
        (0, {"first": True}),
        (0, {"last": 1}),
        (1, {"first": 4}),
        (1, {"last": 5}),
        (0, {"name": "å"}),
        (1, {"folder": "Shots/01"}),
        (0, {"extra": "x"}),
    ],
)
def test_invalid_shot(package, index, changes):
    root, plan, hashes = package
    plan["shots"][index].update(changes)
    hashes["Plan.json"] = _write(root / "Plan.json", json.dumps(plan).encode())
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize(
    ("key", "data"),
    [
        ("Shots/02/0003.png", _png(16)),
        ("Shots/01/0001.png", _png(color=6)),
        ("Shots/01/0001.png", _png(animated=True)),
        ("Shots/01/0001.png", _png(width=4)),
        ("Titles/0002.png", _png()),
        ("Titles/0002.png", _png(16, 6)),
        ("Sound/Room tone.wav", _wav(frames=3)),
        ("Sound/Mix.wav", _wav()[:-1]),
    ],
)
def test_bad_media_with_matching_hashes(package, key, data):
    root, _, hashes = package
    hashes[key] = _write(root / key, data)
    with pytest.raises(ValueError):
        load(root, _pin(root, hashes))


@pytest.mark.parametrize("bits", [16, 24])
@pytest.mark.parametrize("extended", [True, False])
def test_wav_clock_and_padded_chunk(tmp_path, bits, extended):
    path = tmp_path.resolve() / "sample.wav"
    path.write_bytes(_wav(bits, extended))
    assert wav_info(path, 4) == (bits, 80 if extended else 56)
    with pytest.raises(ValueError):
        wav_info(path, 3)


@pytest.mark.parametrize("byte", [0, 4, 8, 20, 22, 24, 28, 32, 34, 36, 38, 40, 44, 76])
def test_wrong_extensible_format_or_clock(tmp_path, byte):
    path = tmp_path.resolve() / "sample.wav"
    data = bytearray(_wav(24, extended=True))
    data[byte] ^= 1
    path.write_bytes(data)
    with pytest.raises(ValueError):
        wav_info(path, 4)


def test_riff_bounds_and_unique_chunks(tmp_path):
    path = tmp_path.resolve() / "sample.wav"
    raw = _wav()
    fmt, data = raw[12:36], raw[48:]
    for chunks in (fmt + fmt + data, fmt + data + data, data + fmt, fmt + data[:-2]):
        path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)
        with pytest.raises(ValueError):
            wav_info(path, 4)
