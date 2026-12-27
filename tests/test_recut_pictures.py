"""Synthetic PNG controls for lossless edits, handle scans and title rounding."""

import sys
from hashlib import sha256
from pathlib import Path
from struct import pack
from zlib import compress, crc32

import pytest

from leonardo.recut.pictures import render, suspect


@pytest.fixture
def film():
    pytest.importorskip("numpy")
    return pytest.importorskip("cv2")


@pytest.fixture
def plan():
    return {
        "film": "Test",
        "fps": 24,
        "frames": 6,
        "size": [1, 1],
        "shots": [
            {"name": "Wide", "folder": "Shots/01", "first": 1, "last": 5},
            {"name": "Close", "folder": "Shots/02", "first": 3, "last": 6},
        ],
        "cuts": [1, 4],
        "title": {"name": "Titles", "folder": "Titles", "first": 4, "last": 5},
        "audio": ["Mix.wav"],
    }


def _chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


def _png(pixels, bits=8, *, width=1, level=6, extra=b""):
    assert len(pixels) % width == 0
    channels = len(pixels[0])
    color = {1: 3, 3: 2, 4: 6}[channels]
    header = pack(">IIBBBBB", width, len(pixels) // width, bits, color, 0, 0, 0)
    fmt = ">" + ("H" if bits == 16 else "B") * channels
    raw = b"".join((b"\0" if i % width == 0 else b"") + pack(fmt, *p) for i, p in enumerate(pixels))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + extra
        + _chunk(b"IDAT", compress(raw, level))
        + _chunk(b"IEND", b"")
    )


def _put(root, folder, frame, data):
    path = root / folder / f"{frame:04}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


RGB = _png([(1, 2, 3)])
RGBA = _png([(1, 2, 3, 4)])
ANIMATION = _chunk(b"acTL", pack(">II", 1, 0)) + _chunk(
    b"fcTL", pack(">IIIIIHHBB", 0, 1, 1, 0, 0, 1, 24, 0, 0)
)


@pytest.mark.parametrize("bits", [8, 16])
def test_suspect_scans_handles_and_resets_between_shots(tmp_path, plan, film, bits):
    for shot, codes in zip(plan["shots"], [[0, 0, 1, 2, 2], [2, 2, 2, 3]], strict=True):
        for frame, code in enumerate(codes, shot["first"]):
            data = _png([(0, code, 0)], bits, level=0 if frame % 2 else 9)
            _put(tmp_path, shot["folder"], frame, data)
    assert suspect(tmp_path, plan) == [
        {"shot": 1, "frame": 1, "kind": "black"},
        {"shot": 1, "frame": 2, "kind": "black"},
        {"shot": 1, "frame": 5, "kind": "repeat"},
        {"shot": 2, "frame": 4, "kind": "repeat"},
        {"shot": 2, "frame": 5, "kind": "repeat"},
    ]


@pytest.mark.parametrize("bits", [8, 16])
def test_render_recut_and_straight_title(tmp_path, plan, film, bits):
    alphas = [a for code in range(256) for a in (code, 255 - code)]
    plan["size"] = [2, 256]
    maximum = (1 << bits) - 1
    colors = {}
    for index, shot in enumerate(plan["shots"], 1):
        for frame in range(shot["first"], shot["last"] + 1):
            rgb = (index * 71 + frame, maximum, 0)
            colors[index, frame] = rgb
            data = _png([rgb] * len(alphas), bits, width=2, level=0)
            _put(tmp_path, shot["folder"], frame, data)
    for frame in (4, 5):
        title = [(frame, 0, 255, a) for a in alphas]
        _put(tmp_path, "Titles", frame, _png(title, width=2))

    output = tmp_path / "output"
    hashes = render(tmp_path, plan, [1, 5], output)
    assert hashes == {path.name: sha256(path.read_bytes()).hexdigest() for path in output.iterdir()}
    assert list(hashes) == [f"{i:04}.png" for i in range(1, 7)]
    for frame, name in enumerate(hashes, 1):
        index = 1 if frame < 5 else 2
        source = tmp_path / f"Shots/{index:02}" / name
        target = output / name
        rgb = colors[index, frame]
        assert source.read_bytes() == _png([rgb] * len(alphas), bits, width=2, level=0)
        assert not source.samefile(target)
        if frame in (4, 5):
            actual = film.imread(str(target), film.IMREAD_UNCHANGED)
            assert actual.dtype.itemsize * 8 == bits
            expected = [
                [
                    round((background * (255 - a) + foreground * (maximum // 255) * a) / 255)
                    for background, foreground in zip(rgb, (frame, 0, 255), strict=True)
                ]
                for a in alphas
            ]
            assert actual[:, :, ::-1].reshape(-1, 3).tolist() == expected
        else:
            assert target.read_bytes() == source.read_bytes()


def test_unused_handle_checked_only_by_scan(tmp_path, plan, film):
    plan["title"] = None
    for shot in plan["shots"]:
        for frame in range(shot["first"], shot["last"] + 1):
            data = b"fault" if shot["folder"] == "Shots/02" and frame == 3 else RGB
            _put(tmp_path, shot["folder"], frame, data)
    output = tmp_path / "out"
    assert render(tmp_path, plan, [1, 6], output) == {
        f"{i:04}.png": sha256(RGB).hexdigest() for i in range(1, 7)
    }
    with pytest.raises(ValueError, match="Shots/02/0003.png"):
        suspect(tmp_path, plan)


@pytest.mark.parametrize(
    "starts", [[], [1], [1, 3, 5], [2, 4], [1, 1], [1, 2], [1, 7], [True, 4], [1, 4.0]]
)
def test_invalid_cut_precedes_writes(tmp_path, plan, starts):
    output = tmp_path / "out"
    with pytest.raises(ValueError):
        render(tmp_path, plan, starts, output)
    assert not output.exists()


def test_exclusive_output(tmp_path, plan, film):
    existing = _put(tmp_path, "out", 1, b"original")
    with pytest.raises(FileExistsError):
        render(tmp_path, plan, plan["cuts"], existing.parent)
    assert existing.read_bytes() == b"original"


@pytest.mark.parametrize(
    "bad",
    [
        b"other",
        RGBA,
        _png([(1, 2, 3)] * 2),
        _png([(0,)], extra=_chunk(b"PLTE", b"\x01\x02\x03")),
        _png([(1, 2, 3)], extra=ANIMATION),
        _png([(1, 2, 3)], extra=_chunk(b"tRNS", pack(">HHH", 1, 2, 3))),
        RGB[:-12],
        RGB[:-1] + b"\0",
        RGB[:33] + _chunk(b"IDAT", b"broken") + RGB[-12:],
    ],
)
def test_bad_plate(tmp_path, plan, film, bad):
    _put(tmp_path, "Shots/01", 1, bad)
    with pytest.raises(ValueError, match="Shots/01/0001.png"):
        render(tmp_path, plan, plan["cuts"], tmp_path / "out")


@pytest.mark.parametrize("bad", [RGB, _png([(1, 2, 3, 4)], 16), _png([(1, 2, 3, 4)] * 2)])
def test_bad_title(tmp_path, plan, film, bad):
    plan["title"]["first"] = 1
    _put(tmp_path, "Shots/01", 1, RGB)
    _put(tmp_path, "Titles", 1, bad)
    with pytest.raises(ValueError, match="Titles/0001.png"):
        render(tmp_path, plan, plan["cuts"], tmp_path / "out")


def test_wrong_encoded_pixels(tmp_path, plan, film, monkeypatch):
    plan["title"]["first"] = 1
    _put(tmp_path, "Shots/01", 1, RGB)
    _put(tmp_path, "Titles", 1, _png([(255, 255, 255, 255)]))
    encode = film.imencode
    monkeypatch.setattr(film, "imencode", lambda ext, image: encode(ext, image * 0))
    with pytest.raises(ValueError, match="Composite verification"):
        render(tmp_path, plan, plan["cuts"], tmp_path / "out")


def test_changed_readback(tmp_path, plan, film, monkeypatch):
    plan["title"] = None
    _put(tmp_path, "Shots/01", 1, RGB)
    output = tmp_path / "out"
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: b"fault" if p.parent == output else read(p))
    with pytest.raises(ValueError, match="write failed"):
        render(tmp_path, plan, plan["cuts"], output)


def test_missing_film_extras(tmp_path, plan, monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", None)
    with pytest.raises(RuntimeError, match=r"leonardo\[film\]"):
        suspect(tmp_path, plan)
