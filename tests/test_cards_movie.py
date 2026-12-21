"""Tiny generated RGB takes only. No renderer or project data."""

import hashlib
import io
import json
import shutil
import subprocess

import pytest
from PIL import Image, ImageFile, PngImagePlugin

from experiments import cards_movie as movie

SIZE = (32, 18)


@pytest.fixture
def take(tmp_path, monkeypatch):
    monkeypatch.setitem(movie._SIZES, 360, SIZE)
    folder = tmp_path / "private % input"
    folder.mkdir()
    tags = PngImagePlugin.PngInfo()
    tags.add_text("title", "private-source")
    for n in range(1, 97):
        image = Image.new("RGB", SIZE, (n, 255 - n, 17 * n % 256))
        image.putpixel((n % 32, n % 18), (255, 0, 1))
        image.save(folder / f"frame_{n:04}.png", pnginfo=tags)
    (folder / "receipt.json").write_text("unrelated")
    return folder, tmp_path / "private output"


def run(take):
    return movie.main([*map(str, take), "--height", "360"])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_archive_round_trip(take):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg tools unavailable")
    encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"])
    if b"libx264rgb" not in encoders:
        pytest.skip("FFmpeg lacks libx264rgb")
    folder, out = take
    assert run(take) == 0
    assert {p.name for p in out.iterdir()} == {"movie.mp4", "receipt.json"}
    text = (out / "receipt.json").read_text()
    data = json.loads(text)
    mp4 = (out / "movie.mp4").read_bytes()
    assert "private" not in text and str(folder.parent) not in text
    assert b"private" not in mp4 and b"x264 - core" not in mp4
    assert data["movie_bytes"] == len(mp4)
    assert data["movie_sha256"] == sha(mp4)
    assert data["frames"] == list(range(1, 97))
    assert data["fps"] == 24
    paths = sorted(folder.glob("*.png"))
    assert data["png_sha256"] == [sha(path.read_bytes()) for path in paths]
    expected = []
    for path in paths:
        with Image.open(path) as png:
            expected.append(sha(png.tobytes()))
    assert expected == data["rgb24_sha256"] == data["decoded_rgb24_sha256"]
    probe = data["probe"]
    assert probe["pix_fmt"] == "gbrp"
    numerator, denominator = map(int, probe["time_base"].split("/"))
    assert denominator == numerator * probe["ticks_per_frame"] * 24
    assert probe["pts"] == [n * probe["ticks_per_frame"] for n in range(96)]
    timing = data["timings"]
    for phase in ("encode", "probe", "decode"):
        child = timing[phase]
        assert timing["wall_s"] >= child["wall_s"] > 0
        assert child["cpu_s"] is None or child["cpu_s"] >= 0
        assert child["peak_rss_bytes"] is None or child["peak_rss_bytes"] >= 0
    assert run(take) == 2
    assert (out / "receipt.json").read_text() == text
    assert (out / "movie.mp4").read_bytes() == mp4


@pytest.mark.parametrize("problem", ["missing", "extra", "symlink", "rgba", "size", "end", "crc"])
def test_reject_bad_take(take, problem):
    folder, out = take
    first = folder / "frame_0001.png"
    if problem == "missing":
        first.unlink()
    elif problem == "extra":
        (folder / "more.PNG").write_bytes(first.read_bytes())
    elif problem == "symlink":
        first.unlink()
        first.symlink_to(folder / "frame_0002.png")
    elif problem == "rgba":
        Image.new("RGBA", SIZE).save(first)
    elif problem == "size":
        Image.new("RGB", (32, 17)).save(first)
    elif problem == "end":
        first.write_bytes(first.read_bytes()[:-1])
    else:
        bad = bytearray(first.read_bytes())
        bad[-13] ^= 1
        first.write_bytes(bad)
    assert run(take) == 2
    assert not (out / "receipt.json").exists()
    assert not (out / "movie.mp4").exists()


def test_strict_decoder_and_fresh_output(take, monkeypatch):
    _, out = take
    with monkeypatch.context() as patch:
        patch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
        assert run(take) == 2
        assert not out.exists()
    out.mkdir()
    assert run(take) == 2
    assert not list(out.iterdir())


def report():
    return {
        "format": {"format_name": "mov,mp4"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 32,
                "height": 18,
                "pix_fmt": "gbrp",
                "color_range": "pc",
                "color_space": "gbr",
                "avg_frame_rate": "24/1",
                "r_frame_rate": "24/1",
                "nb_frames": "96",
                "nb_read_frames": "96",
                "start_pts": 0,
                "time_base": "1/24000",
                "duration_ts": 96000,
            }
        ],
        "frames": [{"pts": n * 1000, "duration": 1000} for n in range(96)],
    }


def test_probe_requires_every_pts_and_duration():
    data = report()
    assert movie._validate_probe(data, SIZE)["ticks_per_frame"] == 1000
    for key, value in (("pts", 47001), ("pts", 46000), ("pts", 47000.0), ("duration", 999)):
        data = report()
        data["frames"][47][key] = value
        with pytest.raises(ValueError):
            movie._validate_probe(data, SIZE)
    data = report()
    data["frames"].pop()
    with pytest.raises(ValueError):
        movie._validate_probe(data, SIZE)


def test_accept_only_known_demuxer_defaults():
    data = report()
    tags = {"language": "und", "vendor_id": "[0][0][0][0]", "encoder": "Lavc60.31.102 libx264rgb"}
    data["streams"][0]["tags"] = tags
    assert movie._validate_probe(data, SIZE)["ticks_per_frame"] == 1000
    for key in ("vendor_id", "encoder", "handler_name", "language", "private"):
        data["streams"][0]["tags"] = {**tags, key: "artist"}
        with pytest.raises(ValueError):
            movie._validate_probe(data, SIZE)


def test_probe_requires_one_stream_and_complete_frame_info():
    data = report()
    data["streams"].append(data["streams"][0])
    with pytest.raises(ValueError):
        movie._validate_probe(data, SIZE)
    data = report()
    del data["frames"][0]["pts"]
    with pytest.raises(ValueError):
        movie._validate_probe(data, SIZE)


def test_reject_diagnostics_even_with_success_status(monkeypatch):
    def noisy(command, stdin, stdout, stderr):
        stderr.write(b"decode error")
        return {}

    monkeypatch.setattr(movie.paper_series, "_timed", noisy)
    with pytest.raises(ValueError, match="ffprobe"):
        movie._run(["ffprobe"])


@pytest.mark.parametrize(
    "key,value",
    [
        ("time_base", "1/0"),
        ("time_base", "1/1000"),
        ("duration_ts", 95999),
        ("nb_read_frames", "95"),
        ("pix_fmt", "yuv444p"),
        ("color_range", "tv"),
        ("tags", {"title": "private"}),
        ("avg_frame_rate", "25/1"),
    ],
)
def test_invalid_probe_stream(key, value):
    data = report()
    data["streams"][0][key] = value
    with pytest.raises(ValueError):
        movie._validate_probe(data, SIZE)


@pytest.mark.parametrize("decoded", [b"defabc", b"abcdefg", b"abcde", b"abcdeg"])
def test_rgb_must_match_in_order_and_length(decoded):
    raw = io.BytesIO(b"abcdef")
    with pytest.raises(ValueError):
        movie._verify(raw, io.BytesIO(decoded), (1, 1), [sha(b"abc"), sha(b"def")])


def test_matching_bytes_still_require_source_digest():
    with pytest.raises(ValueError):
        movie._verify(io.BytesIO(b"abc"), io.BytesIO(b"abc"), (1, 1), [sha(b"xyz")])


@pytest.mark.parametrize("change", ["png", "movie", "new_frame", "hash"])
def test_recheck_after_decode(take, monkeypatch, change):
    folder, out = take

    def encode(raw, path, size):
        path.write_bytes(b"movie")
        shutil.copyfileobj(raw, staged)

    def decode(path, decoded):
        decoded.write(staged.getvalue())
        if change == "png":
            first = folder / "frame_0001.png"
            replacement = folder / "replacement"
            replacement.write_bytes(first.read_bytes())
            replacement.replace(first)
        elif change == "movie":
            path.write_bytes(b"changed")
        elif change == "new_frame":
            (folder / "frame_0097.png").touch()
        else:
            monkeypatch.setattr(movie, "_sha", lambda *args: "0" * 64)

    staged = io.BytesIO()
    monkeypatch.setattr(movie, "_encode", encode)
    monkeypatch.setattr(movie, "_probe", lambda *args: ({}, {}))
    monkeypatch.setattr(movie, "_decode", decode)
    assert run(take) == 2
    assert not list(out.iterdir())
