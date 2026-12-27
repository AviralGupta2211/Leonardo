"""Synthetic three-pixel strips, with the complete production edit and audio clocks."""

import json
import struct
import tempfile
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from experiments.studio_exchange import conform, media


def _png(strip):
    ok, data = cv2.imencode(".png", strip)
    assert ok
    return data.tobytes()


def _wav(path, bits, samples, first=-1, last=None, *, extended=False):
    # Sparse stereo PCM. An odd chunk with a false marker precedes the actual payload.
    width = bits // 8
    length = samples * 2 * width
    kind = 65534 if extended else 1
    fmt = struct.pack("<HHIIHH", kind, 2, 48000, 96000 * width, 2 * width, bits)
    if extended:
        fmt += struct.pack("<HHI", 22, bits, 3) + bytes.fromhex("0100000000001000800000aa00389b71")
    header = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
    header += b"JUNK\x05\0\0\0data!\0data" + struct.pack("<I", length)
    tail = b"JUNK\x02\0\0\0xy"
    with path.open("wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(header) + length + len(tail)) + header)
        f.write(first.to_bytes(width, "little", signed=True))
        f.seek(length - 2 * width, 1)
        if last is None:
            last = -(1 << (bits - 1))
        f.write(last.to_bytes(width, "little", signed=True) + tail)


@pytest.fixture(params=["Forge", "Iris"])
def case(request, tmp_path, monkeypatch):
    film = request.param
    plan = media.plan
    monkeypatch.setattr(media, "plan", lambda name: plan(name) | {"size": [3, 1]})
    edit = media.plan(film)
    iris = film == "Iris"
    ends = [60, 132, 204, 276, 360] if iris else [36, 72, 96]
    bits, samples = (16 if iris else 24), ends[-1] * 2000
    with tempfile.TemporaryDirectory(dir=tmp_path.resolve()) as folder:
        source, returned = Path(folder) / "D", Path(folder) / "R"
        (source / "Sound").mkdir(parents=True)
        returned.mkdir(mode=0o700)
        if iris:
            (source / "Titles").mkdir()
        for i, name in enumerate(edit["audio"]):
            _wav(source / "Sound" / name, bits, samples, first=i * 50 - 1, extended=not iris)
        _wav(returned / "Mix.wav", bits, samples)
        changes = {}
        for i, shot in enumerate(edit["shots"]):
            directory = source / shot["folder"]
            directory.mkdir(parents=True)
            for n in range(shot["first"], shot["last"] + 1):
                name = f"{n:04}.png"
                strip = np.array([[[30 * i, n * 7 % 256, 255], [16, 156, 246], [0, 0, 0]]], "u1")
                plate = strip
                if iris:
                    plate = strip.astype("u2") * 257
                    plate[0, 1] = [4096, 40000, 63123]
                (directory / name).write_bytes(_png(plate))
                if iris and n >= 277:
                    title = [[[1, 2, 3, 0], [221, 11, 72, 128], [9, n % 256, 100, 255]]]
                    (source / "Titles" / name).write_bytes(_png(np.array(title, "u1")))
                    # Rounding the plate before compositing would give 159 in red.
                    strip[0, 1:] = [[119, 83, 158], [9, n % 256, 100]]
                if (i == 0 or n > ends[i - 1]) and n <= ends[i]:
                    (returned / name).write_bytes(_png(strip))
                elif i == 0:
                    changes[name] = _png(strip)
        yield film, source, returned, bits, samples, changes


def test_both_cuts_and_cli(case, capsys):
    film, source, returned, _, samples, changes = case
    args = [film, "Original", str(source), str(returned)]
    assert conform.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] and report["frames"] == samples // 2000
    assert report["samples_per_channel"] == samples
    assert report["max_rgb_error"] == report["max_pcm_error"] == 0
    args[1] = "Revision"
    assert conform.main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["passed"] and report["max_rgb_error"] == 30
    assert report["worst_frame"] == (37 if film == "Forge" else 61)
    for name, data in changes.items():
        (returned / name).write_bytes(data)
    report = conform.conform(film, "Revision", source, returned)
    assert report["passed"] and report["max_rgb_error"] == 0


def test_frame_shift_title_and_signed_audio(case):
    film, source, returned, bits, samples, _ = case
    args = film, "Original", source, returned
    last = samples // 2000
    path = returned / f"{last:04}.png"
    strip = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    path.write_bytes((returned / f"{last - 1:04}.png").read_bytes())
    report = conform.conform(*args)
    assert not report["passed"] and report["worst_frame"] == last

    strip[0, 1, 2] -= 1
    path.write_bytes(_png(strip))
    _wav(returned / "Mix.wav", bits, samples, first=0)
    report = conform.conform(*args)
    assert report["passed"] and report["max_rgb_error"] == report["max_pcm_error"] == 1
    assert report["worst_sample"] == 0 and report["worst_channel"] == "L"

    strip[0, 1, 2] -= 1
    path.write_bytes(_png(strip))
    report = conform.conform(*args)
    assert not report["passed"] and report["max_rgb_error"] == 2
    assert report["worst_pixel"] == {"x": 1, "y": 0, "channel": "R"}
    strip[0, 1, 2] += 2
    path.write_bytes(_png(strip))
    _wav(returned / "Mix.wav", bits, samples, first=1)
    report = conform.conform(*args)
    assert not report["passed"] and report["max_pcm_error"] == 2
    _wav(returned / "Mix.wav", bits, samples, last=(1 << (bits - 1)) - 1)
    report = conform.conform(*args)
    assert not report["passed"] and report["max_pcm_error"] == (1 << bits) - 1
    assert report["worst_sample"] == samples - 1 and report["worst_channel"] == "R"


def test_reject_invalid_returns(case, capsys):
    film, source, returned, bits, samples, _ = case
    args = [film, "Original", str(source), str(returned)]

    def rejected():
        assert conform.main(args) == 1
        report = json.loads(capsys.readouterr().out)
        assert not report["passed"] and report["error"]
        assert str(returned) not in report["error"]

    path = returned / "0001.png"
    good = path.read_bytes()
    path.unlink()
    rejected()
    path.symlink_to(returned / "0002.png")
    rejected()
    path.unlink()
    path.write_bytes(good[:-12])
    rejected()
    for shape, dtype in [((1, 3, 3), "u2"), ((1, 3, 4), "u1"), ((1, 2, 3), "u1")]:
        path.write_bytes(_png(np.zeros(shape, dtype)))
        rejected()
    path.write_bytes(good)
    (returned / "extra").mkdir()
    with pytest.raises(ValueError, match="unexpected"):
        conform.conform(film, "Original", source, returned)
    (returned / "extra").rmdir()
    for depth, length in [(bits, samples - 1), (40 - bits, samples)]:
        _wav(returned / "Mix.wav", depth, length)
        with pytest.raises(ValueError, match="PCM"):
            conform.conform(film, "Original", source, returned)
