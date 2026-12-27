"""Analytic gratings, graduation and pointer for the stationary exposure diagnostic."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from experiments.iris import exposure_check as check


def plate(fine=20, broad=30, shift=0, label=True):
    image = np.zeros((1080, 1920, 3), np.uint16)
    x = np.arange(768) * 2 * np.pi
    wave = 100 + broad * np.sin(x / 64) + fine * np.cos(x / 20)
    image[160:256, 416:1184] = np.rint(257 * wave)[:, None]
    image[850:1050, 950:971, 2] = 65535
    if label:
        image[720:781, 955 + shift : 966 + shift] = 65535
        image[604:685, 896:915] = 65535
        image[670:681, 934:945] = 65535
        image[604:685, 974:1023] = 65535
    return image


@pytest.fixture
def files():
    with TemporaryDirectory(dir=Path.cwd()) as folder:
        roots = [Path(folder) / role for role in check.ROLES]
        for root, image in zip(roots, (plate(), plate(10), plate(0, label=False)), strict=True):
            root.mkdir()
            for frame in (78, 86, 93, 103):
                image[0, 0] = frame
                assert cv2.imwrite(str(root / f"{frame:04}.png"), image)
        yield roots, Path(folder) / "result.json"


def test_cli(files):
    roots, report = files
    args = [str(path) for path in (*roots, report)]
    subprocess.run(
        [sys.executable, "-B", "-m", "experiments.iris.exposure_check", *args], check=True
    )
    raw = report.read_text()
    result = json.loads(raw)
    assert result["met_target"] and str(report.parent) not in raw and ".png" not in raw
    assert [row["frame"] for row in result["frames"]] == [78, 86, 93, 103]
    for row in result["frames"]:
        assert row["reference"]["offset_px"] is None
        assert row["short"]["offset_px"] == row["prediction"]["offset_px"] == 0
        for role, root in zip(check.ROLES, roots, strict=True):
            source = root / f"{row['frame']:04}.png"
            assert row[role]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    for key, expected in (("mae", 0.5), ("fine", 0.5), ("broad", 1)):
        assert result["summary"][f"median_{key}_ratio"] == pytest.approx(expected, abs=0.001)
    with pytest.raises(FileExistsError):
        check.main(args)
    assert report.read_text() == raw


@pytest.mark.parametrize(
    "fault", ["missing", "symlink", "hardlink", "root", "8bit", "size", "gray", "truncated"]
)
def test_invalid_input(files, fault):
    roots, report = files
    source = roots[2] / "0078.png"
    source.unlink()
    if fault == "symlink":
        source.symlink_to(roots[0] / source.name)
    elif fault == "hardlink":
        source.hardlink_to(roots[0] / source.name)
    elif fault == "root":
        roots[2] = report.parent / "alias"
        roots[2].symlink_to(roots[1], target_is_directory=True)
    elif fault == "8bit":
        assert cv2.imwrite(str(source), plate().astype(np.uint8))
    elif fault == "size":
        assert cv2.imwrite(str(source), plate()[:-1])
    elif fault == "gray":
        assert cv2.imwrite(str(source), plate()[:, :, 0])
    elif fault == "truncated":
        source.write_bytes((roots[0] / source.name).read_bytes()[:40])
    with pytest.raises(ValueError):
        check.main([str(path) for path in (*roots, report)])
    assert not report.exists()


def test_crop_channels_and_row_boundary(rows):
    short = plate()
    prediction, reference = short.copy(), short.copy()
    reference[160, 416, 0] -= 14
    reference[255, 1183, 1] += 10
    reference[255, 1183, 2] += 1
    prediction[255, 1183, 1] += 10
    prediction[256:300] = 123
    row = check.compare(78, short, prediction, reference)
    assert row["short"]["mae_255"] == 25 / (96 * 768 * 3 * 257)
    assert row["mae_ratio"] == 0.60
    assert row["rows_300_exact"]
    prediction[300, -1, 2] ^= 1
    rows[0] = check.compare(78, short, prediction, reference)
    assert not rows[0]["rows_300_exact"] and not check.score(rows)["met_target"]


@pytest.fixture
def rows():
    good = check.compare(78, plate(), plate(10), plate(0))
    return [dict(good, frame=frame) for frame in check.FRAMES]


@pytest.mark.parametrize(
    "key,low,high,step",
    [("mae", 0.4, 0.8, 0.01), ("fine", 0.4, 0.8, 0.01), ("broad", 0.6, 0.9, -0.01)],
)
def test_median_limits(rows, key, low, high, step):
    for row, value in zip(rows, (low, 0.96, 0.1, high), strict=True):
        row[f"{key}_ratio"] = value
    assert check.score(rows)["met_target"]
    rows[0][f"{key}_ratio"] += step
    assert not check.score(rows)["met_target"]


def test_one_bad_frame_or_incomplete_support(rows):
    with pytest.raises(ValueError):
        check.score(rows[:-1])

    def rejected(gate, short, prediction, reference):
        rows[0] = check.compare(78, short, prediction, reference)
        result = check.score(rows)
        assert not result["met_target"] and not result["summary"]["checks"][gate]
        if gate in ("mae", "fine", "broad"):
            assert result["summary"][f"median_{gate}_ratio"] is None
        json.dumps(result, allow_nan=False)

    rejected("all_improved", plate(), plate(), plate(0))
    rejected("mae", plate(), plate(10), plate())
    rejected("fine", plate(0.5), plate(0), plate(0))
    rejected("broad", plate(20, 0.5), plate(10, 0.5), plate(0, 0.5))
    rejected("offsets_match", plate(), plate(10, shift=4), plate(0))
    rejected("offsets_match", plate(label=False), plate(10, label=False), plate(0))
    rejected("offsets_match", plate(), plate(10, label=False), plate(0))
