"""Synthetic chart controls. Only the on-disk round trip needs FFmpeg."""

import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from experiments.studio_exchange import chart

np = pytest.importorskip("numpy")


def test_linear_premultiplied_landmarks():
    card = chart.source()
    assert card.shape == (180, 320, 4)
    assert np.all(card[0, :, 3] == 1)
    assert np.all(np.diff(card[0, :, 0]) >= 0)
    assert tuple(card[0, 96]) == (0.18, 0.18, 0.18, 1)
    assert tuple(card[0, 319]) == (4, 4, 4, 1)
    assert tuple(card[150, 0]) == (0, 0, 0, 0)
    assert tuple(card[150, 160]) == (0.75, 0.25, 0.0625, 0.5)
    assert tuple(card[150, 319]) == (1.5, 0.5, 0.125, 1)
    assert card[120, 160, 3] > card[179, 160, 3]


def _plates():
    card = chart.source()
    black = card.copy()
    black[..., 3] = 1
    white = card[..., :3] + (1 - card[..., 3, None])
    return {"Card.exr": card, "Black.exr": black, "White.exr": white}


@pytest.fixture
def plates(monkeypatch):
    files = _plates()
    monkeypatch.setattr(chart, "_read", lambda path: files[path.name])
    return files


def test_one_pixel_and_absolute_threshold(plates):
    assert chart.check(".") == {
        "pixels": 57600,
        "max_abs": dict.fromkeys(plates, 0),
        "passed": True,
    }
    plates["Card.exr"][179, 0, 0] = 0.0025
    assert chart.check(".")["passed"]
    plates["Card.exr"][179, 0, 0] = 0.002501
    plates["Black.exr"][179, 319, 3] = 0.5
    plates["White.exr"][0, 319, 2] += 0.003
    report = chart.check(".")
    assert not report["passed"]
    assert report["max_abs"] == pytest.approx(
        {"Card.exr": 0.002501, "Black.exr": 0.5, "White.exr": 0.003}
    )


@pytest.mark.parametrize("fault", ["vertical", "horizontal", "clip", "double_gamma", "alpha"])
def test_transfer_errors(plates, fault):
    rgb = plates["White.exr"]
    if fault == "vertical":
        plates["White.exr"] = rgb[::-1]
    elif fault == "horizontal":
        plates["White.exr"] = rgb[:, ::-1]
    elif fault == "clip":
        np.minimum(rgb, 1, out=rgb)
    elif fault == "double_gamma":
        rgb **= (1 / 2.2) ** 2
    else:
        card = plates["Card.exr"]
        rgb[:] = card[..., :3] * card[..., 3:] + (1 - card[..., 3:])
    report = chart.check(".")
    assert not report["passed"]
    assert report["max_abs"]["White.exr"] > 0.1


def test_invalid_samples_and_missing_plate(plates):
    plates["Card.exr"][0, 0, 3] = np.nan
    plates["Black.exr"][0, 0, 2] = np.inf
    del plates["White.exr"]
    report = chart.check(".")
    assert not report["passed"]
    assert report["max_abs"] == {"Card.exr": None, "Black.exr": None, "White.exr": None}
    json.dumps(report, allow_nan=False)


def _exr(image, depth="float"):
    r, g, b, *alpha = image.transpose(2, 0, 1)
    planes = np.stack([g, b, r, *alpha]).astype("<f4")
    fmt = "gbrapf32le -alpha_mode premultiplied" if alpha else "gbrpf32le"
    return chart._ffmpeg(
        planes.tobytes(),
        f"-f rawvideo -pix_fmt {fmt} -s 320x180 -i pipe:0 -c:v exr "
        f"-format {depth} -compression zip16 -f image2pipe",
    )


@pytest.fixture(scope="module")
def ffmpeg_91():
    if not shutil.which("ffmpeg") or not re.match(
        rb"ffmpeg version 9\.1\b", subprocess.check_output(["ffmpeg", "-version"])
    ):
        pytest.skip("Requires the FFmpeg 9.1 native half-float and alpha options")


def test_exr_round_trip_and_incomplete_files(tmp_path, capsys, ffmpeg_91):
    with tempfile.TemporaryDirectory(dir=tmp_path.resolve()) as scratch:
        folder = Path(scratch) / "chart"
        assert chart.main(["create", str(folder)]) == 0
        card = folder / "Card.exr"
        assert list(folder.iterdir()) == [card]
        encoded = card.read_bytes()
        assert b"pixelAspectRatio\0float\0" + struct.pack("<If", 4, 1.0) in encoded
        assert json.loads(capsys.readouterr().out)["max_abs"]["Card.exr"] <= 0.0025
        with pytest.raises(FileExistsError):
            chart.create(folder)
        assert chart.main(["check", str(folder)]) == 1
        assert json.loads(capsys.readouterr().out)["max_abs"]["Black.exr"] is None

        files = _plates()
        black, white = folder / "Black.exr", folder / "White.exr"
        black.write_bytes(_exr(files["Black.exr"], "half"))
        white.write_bytes(_exr(files["White.exr"]))
        assert chart.main(["check", str(folder)]) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["passed"] and max(report["max_abs"].values()) <= 0.0025

        files["Black.exr"][179, 319, 3] = 0.5
        black.write_bytes(_exr(files["Black.exr"], "half"))
        assert chart.check(folder)["max_abs"]["Black.exr"] == 0.5
        card.write_bytes(white.read_bytes())
        with pytest.raises(ValueError, match="half RGBA"):
            chart._read(card)
        card.write_bytes(encoded[:-1])
        black.write_bytes(black.read_bytes() + b"\0")
        white.write_bytes(white.read_bytes().replace(b"lineOrder", b"badHeader", 1))
        assert chart.main(["check", str(folder)]) == 1
        assert json.loads(capsys.readouterr().out)["max_abs"] == dict.fromkeys(files)


@pytest.fixture
def native_chart(tmp_path, ffmpeg_91):
    root = tmp_path.resolve()
    original, returned = root / "Chart", root / "Return"
    assert chart.create(original)["passed"]
    digest = hashlib.sha256((original / "Card.exr").read_bytes()).hexdigest()
    returned.mkdir()
    files = _plates()
    for name in ("Black.exr", "White.exr"):
        (returned / name).write_bytes(_exr(files[name]))
    return original, digest, returned


def test_native_full_float_rgb_and_rgba(native_chart, capsys):
    original, digest, returned = native_chart
    args = ["native", str(original), digest, str(returned)]
    command = [sys.executable, "-B", "-m", "experiments.studio_exchange.chart", *args]
    report = json.loads(subprocess.check_output(command))
    assert report["passed"] and report["pixels"] == 57600
    assert report["card_sha256"] == digest
    assert report["channel_bits"] == {"Card.exr": 16, "Black.exr": 32, "White.exr": 32}
    assert max(report["max_abs"].values()) <= chart.LIMIT
    assert "unverified" in report["scope"]

    white = _plates()["White.exr"]
    white[0, 319, 2] = 1  # Clip one HDR sample from 4.0.
    (returned / "White.exr").write_bytes(_exr(white))
    assert chart.main(args) == 1
    assert json.loads(capsys.readouterr().out)["max_abs"]["White.exr"] == 3


@pytest.mark.parametrize("copied", ["Black.exr", "White.exr"])
def test_native_rejects_copied_half_composites_even_when_pixels_pass(native_chart, copied):
    original, digest, returned = native_chart
    files = _plates()
    for name in ("Black.exr", "White.exr"):
        (original / name).write_bytes(_exr(files[name], "half"))
    assert chart.check(original)["passed"]
    assert chart.native(original, digest, returned)["passed"]
    shutil.copyfile(original / copied, returned / copied)
    report = chart.native(original, digest, returned)
    assert not report["passed"]
    assert report["channel_bits"][copied] == 16
    assert max(report["max_abs"].values()) <= chart.LIMIT


def test_native_verifies_both_card_digest_and_pixels(native_chart):
    original, digest, returned = native_chart
    card = original / "Card.exr"
    changed = chart.source()
    changed[0, 0, 0] = 0.001  # Within tolerance, but the recorded digest must still match.
    card.write_bytes(_exr(changed, "half"))
    stale = chart.native(original, digest, returned)
    assert not stale["passed"] and stale["card_sha256"] is None
    current = hashlib.sha256(card.read_bytes()).hexdigest()
    assert chart.native(original, current, returned)["passed"]

    changed[0, 0, 0] = 0.5
    card.write_bytes(_exr(changed, "half"))
    current = hashlib.sha256(card.read_bytes()).hexdigest()
    report = chart.native(original, current, returned)
    assert not report["passed"] and report["max_abs"]["Card.exr"] == 0.5


def test_native_requires_separate_exact_return_folder(tmp_path):
    root = tmp_path.resolve()
    original, returned = root / "Chart", root / "Return"
    original.mkdir()
    returned.mkdir()
    nested = original / "Return"
    nested.mkdir()
    for folder in (original, nested):
        with pytest.raises(ValueError, match="outside"):
            chart.native(original, "0" * 64, folder)
    alias = root / "Alias"
    alias.symlink_to(returned)
    with pytest.raises(ValueError, match="links"):
        chart.native(original, "0" * 64, alias)
    (returned / "White.exr").touch()
    with pytest.raises(ValueError, match="exactly"):
        chart.native(original, "0" * 64, returned)
    (returned / "Black.exr").touch()
    (returned / "Card.exr").touch()
    with pytest.raises(ValueError, match="exactly"):
        chart.native(original, "0" * 64, returned)


def test_native_rejects_links_to_original(native_chart):
    original, digest, returned = native_chart
    black, white = returned / "Black.exr", returned / "White.exr"
    black.rename(original / black.name)
    white.rename(original / white.name)
    black.symlink_to(original / black.name)
    white.hardlink_to(original / white.name)
    report = chart.native(original, digest, returned)
    assert not report["passed"]
    assert report["max_abs"]["Black.exr"] is None
    assert report["max_abs"]["White.exr"] is None
