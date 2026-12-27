"""Synthetic camera samples with distinct positions and focal lengths on every track."""

import csv
import math

import pytest

from experiments.studio_exchange.camera_keys import render
from experiments.studio_exchange.media import plan


def _reference(film="Forge"):
    spec = plan(film)
    cameras = {f"Lens{i:02}": shot["name"] for i, shot in enumerate(spec["shots"], 1)}
    decisions = {"Original": spec["cuts"], "Revision": spec["revised"]}
    native = "Revision" if film == "Forge" else "Original"
    matrices, lenses = [], []
    for frame in range(1, spec["frames"] + 1):
        poses, optics = [], []
        for i in range(1, len(cameras) + 1):
            poses.append([[1, 0, 0, frame], [0, 1, 0, i], [0, 0, 1, -1.25], [0, 0, 0, 1]])
            optics.append([frame + i / 8, 32, 18, 0, 0])
        matrices.append(poses)
        lenses.append(optics)
    return {
        "film": film,
        "fps": 24,
        "raster": [1920, 1080],
        "first_frame": 1,
        "meters_per_unit": 1,
        "cuts": decisions[native].copy(),
        "native_edit": native,
        "decisions": decisions,
        "cameras": cameras,
        "lens_fields": [
            "focal_mm",
            "filmback_width_mm",
            "effective_height_mm",
            "shift_x",
            "shift_y",
        ],
        "world_from_camera": matrices,
        "lenses": lenses,
    }


@pytest.mark.parametrize(
    "film,count,original,revision",
    [
        ("Forge", 96, [1, 37, 73], [1, 40, 73]),
        ("Iris", 360, [1, 61, 133, 205, 277], [1, 65, 133, 205, 277]),
    ],
)
def test_every_frame_of_both_edits(film, count, original, revision):
    data = render(film, _reference(film))
    assert data.startswith(
        b"edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
        b"focal_mm,width_mm,height_mm,cx_px,cy_px\n"
    )
    assert b"\r" not in data and data.endswith(b"\n")
    rows = list(csv.reader(data.decode("utf-8").splitlines()))
    assert len(rows) == 1 + 2 * count
    for edit, cuts, offset in (("Original", original, 0), ("Revision", revision, count)):
        for frame in range(1, count + 1):
            i = sum(frame >= cut for cut in cuts)
            row = rows[offset + frame]
            assert row[:4] == [edit, str(frame), str(frame - 1), f"Lens{i:02}"]
            assert list(map(float, row[4:7])) == [100 * frame, -100 * i, -125]
            assert list(map(float, row[7:16])) == [0, 0, -1, 1, 0, 0, 0, -1, 0]
            assert list(map(float, row[16:])) == [frame + i / 8, 32, 18, 960, 540]


def test_oblique_camera_and_fractional_horizontal_fit():
    ref = _reference()
    # A small length error on the back axis should disappear in the unit forward vector.
    ref["world_from_camera"][36][1] = [
        [-0.48, 0.64, 0.60000006, 1.25],
        [0.36, -0.48, 0.80000008, -2.5],
        [0.8, 0.6, 0, 0.125],
        [0, 0, 0, 1],
    ]
    ref["lenses"][36][1] = [47.12345678901234, 36, 20.25, 1 / 1024, 3 / 2048]
    row = render("Forge", ref).decode().splitlines()[37].split(",")
    assert row[:4] == ["Original", "37", "36", "Lens02"]
    assert list(map(float, row[4:16])) == pytest.approx(
        [125, 250, 12.5, -0.6, 0.8, 0, -0.48, -0.36, 0.8, 0.64, 0.48, 0.6], abs=1e-14
    )
    assert list(map(float, row[16:])) == [47.12345678901234, 36, 20.25, 958.125, 542.8125]


@pytest.mark.parametrize(
    "path,invalid",
    [
        (("film",), "Iris"),
        (("fps",), 25),
        (("first_frame",), True),
        (("meters_per_unit",), 0.01),
        (("raster",), [1080, 1920]),
        (("native_edit",), "Original"),
        (("cuts", 1), 37),
        (("decisions", "Original", 1), 40),
        (("decisions", "Revision", 0), True),
        (("cameras", "Lens01"), "Contact"),
        (("lens_fields", 3), "shift_y"),
        (("lenses",), []),
        (("world_from_camera", 0), []),
        # Lens03 is inactive at frame one in both edits.
        (("world_from_camera", 0, 2, 0), [1, 0, 0]),
        (("world_from_camera", 0, 2, 3, 0), 1),
        (("world_from_camera", 0, 2, 0, 0), -1),
        (("world_from_camera", 0, 2, 1, 1), 1.01),
        (("world_from_camera", 0, 2, 0, 3), float("nan")),
        (("world_from_camera", 0, 2, 1, 3), 1e308),
        (("lenses", 0, 2, 0), 0),
        (("lenses", 0, 2, 0), 10**400),
        (("lenses", 0, 2, 1), "32"),
        (("lenses", 0, 2, 2), 24),
        (("lenses", 0, 2, 3), False),
        (("lenses", 0, 2, 3), float("inf")),
        (("lenses", 0, 2, 4), 1e308),
    ],
)
def test_bad_reference(path, invalid):
    ref = _reference()
    target = ref
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = invalid
    with pytest.raises(ValueError):
        render("Forge", ref)


def test_reject_skew_even_with_unit_columns():
    ref = _reference()
    pose = ref["world_from_camera"][0][0]
    pose[0][0], pose[2][0] = math.sqrt(1 - 0.001**2), 0.001
    with pytest.raises(ValueError, match="Skewed"):
        render("Forge", ref)
