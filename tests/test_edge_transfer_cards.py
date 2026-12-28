"""Set LEONARDO_EDGE_CARDS to the fresh render directory to also audit every EXR."""

import hashlib
import json
import math
import os
from pathlib import Path

import pytest

from experiments.edge_transfer import cards


def test_crop_from_horizontal_sensor_fit():
    *primary, stress = cards.shots()
    assert [s["frame"] for s in primary] == [1, 2, 3, 4, 5]
    assert all(s["filter"] == "BOX" and not s["stress"] for s in primary)
    assert stress == dict(
        primary[2], id="03_blackman_harris", filter="BLACKMAN_HARRIS", stress=True
    )
    for axis in ("left", "top"):
        assert len({round(s[axis] % 1, 4) for s in primary}) == 5
    assert (primary[0]["left"], primary[0]["top"]) == pytest.approx((77.37, 13.42))
    for shot in primary:
        sx, sy = shot["shift"]
        # Project the same camera-space points with a 36 mm and a 45 mm sensor.
        for x, y, z in ((0, 0, 11), (-2, 1, 9.5), (3, -1.25, 12.7)):
            u = 192 + 384 * (45 / 36 * x / z - sx)
            v = 108 - 384 * (45 / 36 * y / z - sy)
            assert u + shot["left"] == pytest.approx(240 + 480 * x / z)
            assert v + shot["top"] == pytest.approx(135 - 480 * y / z)


def test_hollow_band_has_subpixel_width():
    vertices, faces = [], []
    cards.band(vertices, faces, 0, 0, 1, 0.006)
    assert len(faces) == 192
    for face in faces:
        radii = [math.hypot(*vertices[i]) for i in face]
        assert radii == pytest.approx([1, 1.006, 1.006, 1])
        assert (max(radii) - min(radii)) * 480 / 9.5 < 0.31


def read_alpha(directory, shot, key, np, cv2):
    path = directory / f"{shot['id']}_{key}.exr"
    assert shot[key] == path.name
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == shot["sha256"][key]
    # OpenCV also decodes HALF as float32. Check the EXR channel list on disk.
    channels = data.split(b"channels\0chlist\0", 1)[1][4:]
    for name in "ABGR":
        assert channels[:6] == name.encode() + b"\0\x02\0\0\0"
        channels = channels[18:]
    assert channels[0] == 0
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    wide = key == "wide"
    assert image.shape == ((270, 480, 4) if wide else (216, 384, 4))
    assert image.dtype == np.float32 and np.isfinite(image).all()
    rgb, a = image[..., 2::-1], image[..., 3].astype(float)
    assert a.min() == 0 and a.max() == 1 and ((a > 0) & (a < 1)).sum() > 1500
    assert not a[[0, -1]].any() and not a[:, [0, -1]].any()
    assert rgb.min() == 0 and rgb.max() == 3.5
    # Each emission sums to four, including mixtures at occlusion boundaries.
    assert np.max(np.abs(rgb.sum(axis=2) - 4 * a)) < 1e-5
    for (x, y, z), colour in zip(shot["markers"], cards.COLOURS, strict=True):
        if wide:
            x, y = x + shot["left"], y + shot["top"]
        i, j = int(y), int(x)
        assert tuple(rgb[i, j]) == colour
        patch = a[i - 9 : i + 10, j - 9 : j + 10]
        expected = math.pi * (480 * 0.135 / z) ** 2
        centre = centroid(np, patch) + (j - 9, i - 9)
        assert patch.sum() == pytest.approx(expected, rel=0.02)
        assert math.dist(centre, (x, y)) < 0.06
    return a


def centroid(np, a):
    y, x = np.indices(a.shape)
    return np.array([(x * a).sum(), (y * a).sum()]) / a.sum() + 0.5


def needle_error(np, a, cx, cy):
    # At pose 3 the needle is parallel to the sensor. Its exposed upper edge
    # crosses each selected unit square from left to right, forming a trapezoid.
    cols = np.arange(math.ceil(cx + 3.28 * 480 / 11), int(cx + 3.56 * 480 / 11))
    y = cy - 1.14 * 480 / 11 + (cols + 0.5 - cx) * (0.60 / 3.7)
    keep = np.abs(y % 1 - 0.5) < 0.4
    observed = a[y[keep].astype(int), cols[keep]]
    assert len(observed) >= 7
    return np.abs(observed - (1 - y[keep] % 1)).mean()


def test_rendered_controls(monkeypatch):
    if "LEONARDO_EDGE_CARDS" not in os.environ:
        pytest.skip("Provide LEONARDO_EDGE_CARDS to check native Cycles files")
    directory = Path(os.environ["LEONARDO_EDGE_CARDS"])
    monkeypatch.setenv("OPENCV_IO_ENABLE_OPENEXR", "1")
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    manifest = json.loads((directory / "manifest.json").read_text())
    assert (
        manifest["script_sha256"] == hashlib.sha256(Path(cards.__file__).read_bytes()).hexdigest()
    )
    assert manifest["device"] == "CPU" and manifest["threads"] == 2
    assert manifest["lens_mm"] == 45 and len(set(manifest["seeds"].values())) == 3
    assert manifest["sensor_width_mm"] == 36 and manifest["wide_sensor_width_mm"] == 45
    assert manifest["seeds"] == cards.SEEDS and manifest["samples"] == cards.SAMPLES
    for expected, shot in zip(cards.shots(), manifest["frames"], strict=True):
        assert expected.items() <= shot.items()
        assert shot["projection_max_px"] < 0.001
        assert np.all(np.diff([m[2] for m in shot["markers"]]) < -1)
        native, repeat, wide = [read_alpha(directory, shot, k, np, cv2) for k in cards.SEEDS]
        if shot["frame"] == 3:
            cx, cy = 240 - shot["left"], 135 - shot["top"]
            errors = [needle_error(np, a, cx, cy) for a in (native, repeat)]
            errors.append(needle_error(np, wide, 240, 135))
            print(shot["id"], "needle coverage MAE", np.round(errors, 6))
            assert min(errors) > 0.02 if shot["stress"] else max(errors) < 0.01
        rms = np.sqrt(np.mean((native - repeat) ** 2))
        area = abs(wide.sum() / native.sum() - 1)
        shift = centroid(np, wide) - centroid(np, native)
        drift = math.dist(shift, (shot["left"], shot["top"]))
        print(shot["id"], f"seed RMS {rms:.7f}, relative area {area:.7f}, drift {drift:.6f}px")
        assert 0 < rms < 0.002
        assert area < 0.0001 and drift < 0.01
