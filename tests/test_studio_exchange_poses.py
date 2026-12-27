"""Synthetic rigid stages, including parts outside the landmark sample."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.studio_exchange import poses

HEADER = "frame,part,m00,m01,m02,m03,m10,m11,m12,m13,m20,m21,m22,m23"
IDENTITY = "1,0,0,0,0,1,0,0,0,0,1,0"
FORGE = (
    HEADER
    + "\n"
    + "".join(
        f"{frame},Part{part:03},{IDENTITY}\n" for frame in range(1, 97) for part in range(1, 25)
    )
)


@pytest.fixture
def files(tmp_path):
    folder = tmp_path.resolve()
    return folder / "OriginalPoses.csv", folder / "NativePoses.csv"


def _meshes(frames=96, parts=24):
    np = pytest.importorskip("numpy")
    track = np.tile(np.eye(4), (frames, parts + 3, 1, 1))
    track[:, :parts, 0, 3] = np.arange(frames * parts).reshape(frames, parts) / (frames * parts)
    track[:, parts:] = np.nan  # Omit the trailing cameras just as the stage will.
    return track[:, :parts]


def test_write_order_precision_and_exclusive_creation(files):
    ref, _ = files
    meshes = _meshes()
    meshes[0, 0, :3] = [[0, -1, 0, 1 / 3], [1, 0, 0, -0.25], [0, 0, 1, 5e-324]]
    poses.write(ref, meshes)
    with ref.open(newline="") as stream:
        assert stream.readline() == HEADER + "\n"
        rows = list(csv.reader(stream))
    assert len(rows) == 2304
    assert rows[0] == ["1", "Part001", *map(repr, meshes[0, 0, :3].ravel().tolist())]
    assert rows[23][:2] == ["1", "Part024"]
    assert rows[24][:2] == ["2", "Part001"]
    assert rows[-1][:2] == ["96", "Part024"]
    with pytest.raises(FileExistsError):
        poses.write(ref, meshes)


def test_reject_invalid_arrays_before_creating_output(files):
    ref, _ = files
    meshes = _meshes()
    for invalid in (meshes[:-1], meshes[:, :-1], meshes[..., :3], meshes.astype(complex)):
        with pytest.raises(ValueError):
            poses.write(ref, invalid)
    for row, value in [(0, float("nan")), (1, float("inf")), (2, 1e20), (3, 1e-15)]:
        meshes[-1, -1, row, 0] = value
        with pytest.raises(ValueError):
            poses.write(ref, meshes)
        meshes[-1, -1, row, 0] = 1 if row == 0 else 0
    assert not ref.exists()


def test_iris_last_part_matrix_drift(files):
    ref, obs = files
    meshes = _meshes(360, 174)
    poses.write(ref, meshes)
    meshes[..., 1, 3] = 1e-6  # Within tolerance on every row.
    meshes[-1, -1, 2, 1] = 0.000021
    poses.write(obs, meshes)
    assert poses.check("Iris", ref, obs) == {
        "passed": False,
        "rows": 62640,
        "max_matrix": 0.000021,
        "max_translation_m": 1e-6,
        "worst": {"frame": 360, "part": "Part174"},
    }


@pytest.mark.parametrize(
    "x,y,z,passed,distance",
    [
        ("0.000012", "-.000016", "0", True, 0.00002),
        ("0.000012", "-.000016", "1.5e-5", False, 0.000025),
        ("2e-5", "0", "1e-100", False, 0.00002),
        ("0", "0", "-3e-5", False, 0.00003),
    ],
)
def test_inclusive_matrix_and_euclidean_limits(files, x, y, z, passed, distance):
    ref, obs = files
    ref.write_text(FORGE)
    data = FORGE.replace("1,Part001,1,", "1,Part001,0.99998,", 1)
    obs.write_text(
        data.replace(f"96,Part024,{IDENTITY}", f"96,Part024,1,0,0,{x},0,1,0,{y},0,0,1,{z}")
    )
    report = poses.check("Forge", ref, obs)
    assert report["passed"] is passed
    assert report["max_matrix"] == max(0.00002, abs(float(z)))
    assert report["max_translation_m"] == distance
    assert report["worst"] == (
        {"frame": 1, "part": "Part001"} if passed else {"frame": 96, "part": "Part024"}
    )


@pytest.mark.parametrize(
    "old,new",
    [
        ("m23", "m32"),
        ("1,Part001", "01,Part001"),
        ("1,Part002", "1,Part001"),
        ("1,Part024", "2,Part001"),
        (IDENTITY, IDENTITY[2:]),
        (IDENTITY, IDENTITY + ",0"),
        (IDENTITY, "," * 513),
        (f"96,Part024,{IDENTITY}\n", ""),
        (f"96,Part024,{IDENTITY}\n", f"96,Part024,{IDENTITY}\n\n"),
    ],
)
def test_identical_malformed_exports_cannot_pass(files, old, new):
    for path in files:
        path.write_text(FORGE.replace(old, new, 1))
    with pytest.raises(ValueError):
        poses.check("Forge", *files)


@pytest.mark.parametrize("bad", ["NaN", "-inf", "1e999", "1e-999", "1_0", " 1", "", "１", '"1"x'])
def test_invalid_coefficient(files, bad):
    ref, obs = files
    ref.write_text(FORGE)
    obs.write_text(FORGE.replace(IDENTITY, bad + IDENTITY[1:], 1))
    with pytest.raises(ValueError):
        poses.check("Forge", ref, obs)


def test_require_distinct_bounded_files_without_links(files):
    ref, obs = files
    ref.write_text(FORGE)
    obs.write_text(FORGE)
    link = obs.with_name("link")
    link.symlink_to(obs)
    parent = obs.with_name("folder")
    parent.symlink_to(obs.parent, target_is_directory=True)
    for path in (ref, link, parent / obs.name, obs.parent):
        with pytest.raises(ValueError):
            poses.check("Forge", ref, path)
    with pytest.raises(ValueError):
        poses.write(parent / "new.csv", _meshes())
    with pytest.raises(ValueError):
        poses.check("Unknown", ref, obs)
    with obs.open("wb") as stream:
        stream.truncate(2_000_000)
    with pytest.raises(ValueError, match="bounded"):
        poses.check("Forge", ref, obs)
    obs.write_text(FORGE)
    obs.with_name("alias").hardlink_to(obs)
    with pytest.raises(ValueError):
        poses.check("Forge", ref, obs)


def test_cli_without_site_packages(files):
    def run(code):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-S",
                "-m",
                "experiments.studio_exchange.poses",
                "Forge",
                *files,
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == code and not result.stderr
        return json.loads(result.stdout)

    ref, obs = files
    ref.write_text(FORGE)
    obs.write_text(FORGE)
    assert run(0) == {
        "passed": True,
        "rows": 2304,
        "max_matrix": 0,
        "max_translation_m": 0,
        "worst": {},
    }
    obs.write_text(FORGE.replace(IDENTITY, "1.000021" + IDENTITY[1:], 1))
    assert run(1)["max_matrix"] == 0.000021
    obs.write_text(HEADER)
    assert run(2)["error"]
