"""Synthetic camera transfers with analytically known image coordinates."""

import csv

import pytest

from experiments.studio_exchange import landmarks, media
from experiments.studio_exchange.camera_check import measure, optics

HEADER = (
    "edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
    "focal_mm,width_mm,height_mm,cx_px,cy_px"
)


def _tables(film="Forge"):
    plan = media.plan(film)
    keys = [HEADER.split(",")]
    points = [list(landmarks.FIELDS)]
    part = "Part024" if film == "Forge" else "Part174"
    for edit, cuts in (("Original", plan["cuts"]), ("Revision", plan["revised"])):
        for frame in range(1, plan["frames"] + 1):
            lens = sum(frame >= cut for cut in cuts)
            name = f"Lens{lens:02}"
            cx, cy = (960.375, 539.5) if edit == "Revision" else (960, 540)
            focal = 20 + 5 * lens
            eye = [100 + frame, -200, 300]
            axes = [0.6, 0.8, 0, -0.8, 0.6, 0, 0, 0, 1]
            keys.append([edit, frame, frame - 1, name, *eye, *axes, focal, 32, 18, cx, cy])
            # A plane five metres ahead. One step right spans 25 cm, one step up 10 cm.
            # At 60 pixels per mm of filmback these steps cover 3f and 1.2f pixels.
            for vertex in range(8):
                i, j = vertex - 4, vertex % 3 - 1
                xyz = [(400 + frame - 20 * i) / 100, (-200 - 15 * i) / 100, (30 + j) / 10]
                uv = [cx + 3 * focal * i, cy - 6 * (focal // 5) * j]
                points.append([edit, frame, name, part, vertex, *xyz, *uv])
    return keys, points


def _files(tmp_path, keys, points):
    paths = tmp_path / "Camera.csv", tmp_path / "Scene.csv"
    for path, table in zip(paths, (keys, points), strict=True):
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(table)
    return paths


@pytest.fixture
def iris_optics():
    keys, _ = _tables("Iris")
    # A large synthetic filmback keeps each independent 0.001 mm perturbation
    # within the square-pixel check. Both shifts use the horizontal fit.
    for key in keys[1:]:
        key[-4:] = [1920, 1080, 958.125, 542.8125]
    reference = {
        "lens_fields": [
            "focal_mm",
            "filmback_width_mm",
            "effective_height_mm",
            "shift_x",
            "shift_y",
        ],
        "lenses": [
            [[20 + 5 * i, 1920, 1080, 1 / 1024, 3 / 2048] for i in range(1, 6)] for _ in range(360)
        ],
    }
    return keys, reference


@pytest.mark.parametrize(
    "field, value, failures",
    [
        ("focal_mm", "45.001", []),
        ("focal_mm", "45.001000000000001", ["focal_mm"]),
        ("width_mm", "1919.998999999999999", ["width_mm"]),
        ("height_mm", "1079.998999999999999", ["height_mm"]),
        ("cy_px", "542.732499999999999", ["principal_px"]),
    ],
)
def test_exact_optics_limits_at_last_key(tmp_path, iris_optics, field, value, failures):
    keys, reference = iris_optics
    # All three lengths at the inclusive limit and a 0.06, -0.08 pixel offset.
    keys[-1][-5:] = ["45.001", "1919.999", "1079.999", "958.185", "542.7325"]
    keys[-1][keys[0].index(field)] = value
    path, _ = _files(tmp_path, keys, [])
    report = optics("Iris", path, reference)
    assert report["passed"] is (not failures)
    assert report["keys"] == 720
    assert report["failures"] == failures
    assert report["principal_px"] == pytest.approx(0.1)
    assert report["worst"]["principal_px"] == {"edit": "Revision", "frame": 360, "lens": "Lens05"}


def test_reference_precision_survives_conversion(tmp_path, iris_optics):
    keys, reference = iris_optics
    # Float conversion can hide an integer mm or round away a small horizontal shift.
    lens = reference["lenses"][-1][-1]
    lens[0], lens[3] = 2**53 + 1, 1e-20
    for key in (keys[360], keys[720]):
        key[-5], key[-2] = 2**53, "960.1"
    path, _ = _files(tmp_path, keys, [])
    report = optics("Iris", path, reference)
    assert report["focal_mm"] == 1
    assert report["failures"] == ["focal_mm", "principal_px"]


@pytest.mark.parametrize(
    "index, bad",
    [
        (0, True),
        (1, "1920"),
        (2, 0),
        (3, float("nan")),
        (4, float("inf")),
        (4, 1e308),
        (0, 10**400),
    ],
)
def test_invalid_reference_lens(tmp_path, iris_optics, index, bad):
    keys, reference = iris_optics
    reference["lenses"][0][0][index] = bad
    path, _ = _files(tmp_path, keys, [])
    with pytest.raises(ValueError):
        optics("Iris", path, reference)


@pytest.mark.parametrize("damage", ["fields", "frames", "cameras", "sample"])
def test_exact_reference_structure(tmp_path, iris_optics, damage):
    keys, reference = iris_optics
    if damage == "fields":
        reference["lens_fields"].reverse()
    elif damage == "frames":
        reference["lenses"].pop()
    elif damage == "cameras":
        reference["lenses"][0].pop()
    else:
        reference["lenses"][0][0].pop()
    path, _ = _files(tmp_path, keys, [])
    with pytest.raises(ValueError):
        optics("Iris", path, reference)


@pytest.mark.parametrize("film, count", [("Forge", 1536), ("Iris", 5760)])
def test_both_edits_and_fractional_center_control(tmp_path, film, count):
    files = _files(tmp_path, *_tables(film))
    report = measure(film, *files)
    assert report["passed"] is True
    assert report["rows"] == count
    assert report["screen_px"] == 0
    assert report["worst"]["edit"] == "Original"
    control = measure(film, *files, centered=True)
    assert control["passed"] is False
    assert control["rows"] == count
    assert control["screen_px"] == 0.625
    assert control["worst"]["edit"] == "Revision"


@pytest.mark.parametrize("v, passed", [("539.58", True), ("539.580001", False)])
def test_euclidean_limit_and_last_vertex(tmp_path, v, passed):
    keys, points = _tables()
    # Move the last point by 0.06 horizontally and at least 0.08 vertically.
    points[-1][-2:] = ["1275.435", v]
    report = measure("Forge", *_files(tmp_path, keys, points))
    assert report["passed"] is passed
    assert report["screen_px"] == pytest.approx((0.06**2 + (float(v) - 539.5) ** 2) ** 0.5)
    assert report["worst"] == {"edit": "Revision", "frame": 96, "part": "Part024", "vertex": 7}


def test_tilt_roll_and_depth(tmp_path):
    keys, points = _tables()
    # Rotate the entire first frame by cycling studio axes to Z, X, Y.
    keys[1][4:16] = [300, 101, -200, 0, 0.6, 0.8, 0, -0.8, 0.6, 1, 0, 0]
    for point in points[1:9]:
        x, y, z = point[5:8]
        point[5:8] = [z, -x, -y]
    # Move one landmark halfway to the new eye along its original ray.
    points[1][5:8] = [2.95, -2.91, -0.30]
    assert measure("Forge", *_files(tmp_path, keys, points))["screen_px"] == 0


def test_valid_pose_drift_is_measured(tmp_path):
    keys, points = _tables()
    keys[37][6] += 1  # Raise the Original camera one centimetre at the first cut.
    report = measure("Forge", *_files(tmp_path, keys, points))
    assert report["passed"] is False
    assert report["screen_px"] == 3.6
    assert report["worst"]["frame"] == 37
    assert report["rows"] == 1536


@pytest.mark.parametrize("table", [0, 1], ids=["camera", "landmarks"])
@pytest.mark.parametrize("damage", ["header", "short", "long", "missing", "extra", "duplicate"])
def test_exact_structure(tmp_path, table, damage):
    tables = _tables()
    rows = tables[table]
    if damage == "header":
        rows[0].reverse()
    elif damage == "short":
        rows[1].pop()
    elif damage == "long":
        rows[1].append("")
    elif damage == "missing":
        rows.pop()
    elif damage == "extra":
        rows.append(rows[-1])
    else:
        rows[2] = rows[1]
    with pytest.raises(ValueError):
        measure("Forge", *_files(tmp_path, *tables))


@pytest.mark.parametrize(
    "field, bad",
    [
        ("edit", "Original"),
        ("frame", "037"),
        ("tick24", 37),
        ("lens", "Lens02"),
        ("x_cm", "1e999"),
        ("y_cm", "NaN"),
        ("z_cm", "1_000"),
        ("fx", 0),
        ("rz", 1),
        ("uz", -1),
        ("focal_mm", 0),
        ("width_mm", -32),
        ("height_mm", 19),
        ("cx_px", ""),
        ("cy_px", "inf"),
    ],
)
def test_invalid_camera_even_when_centered(tmp_path, field, bad):
    keys, points = _tables()
    keys[96 + 37][keys[0].index(field)] = bad
    with pytest.raises(ValueError):
        measure("Forge", *_files(tmp_path, keys, points), centered=True)


@pytest.mark.parametrize("damage", ["parallel", "zero_depth", "behind", "nonfinite"])
def test_invalid_projection(tmp_path, damage):
    keys, points = _tables()
    if damage == "parallel":
        keys[1][10:13] = keys[1][7:10]
    elif damage == "zero_depth":
        points[1][5:8] = [1.01, 2, 3]
    elif damage == "behind":
        points[1][5:8] = [-1, 2, 3]
    else:
        points[1][-1] = "NaN"
    with pytest.raises(ValueError):
        measure("Forge", *_files(tmp_path, keys, points))
