"""Portable tiny-scene tests. No renders or original assets are required."""

import math
import shutil
import subprocess

import pytest
from PIL import Image

from experiments import anchor_motion as motion
from experiments.alloy_extract import TRIANGLE

SIZE = (32, 32)
GRAY = Image.new("RGB", SIZE, (100, 100, 100))


@pytest.fixture(scope="session")
def library(tmp_path_factory):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("C++17 compiler unavailable")
    path = tmp_path_factory.mktemp("anchor") / "motion.so"
    subprocess.run(
        [
            compiler,
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "-pedantic",
            "-fPIC",
            "-shared",
            "experiments/anchor_motion.cpp",
            "-o",
            path,
        ],
        check=True,
    )
    return path


def pose(x=0, y=0, angle=0):
    c, s = math.cos(angle), math.sin(angle)
    return [c, s, 0, -s, c, 0, 0, 0, 1, x, y, 0]


def frame(n, *transforms, eye=0, tangent=1):
    return {
        "frame": n,
        "camera": [eye, 0, 0, tangent, 0, 0, -1, 0, 1, 0, 0, 0, 0, 1, 0, 0],
        "transforms": transforms or [pose()],
    }


def plane(z=-4, x0=-6, x1=6, red=1, normal=(0, 0, 1), slope=0):
    points = [(x, y, z + slope * x) for y in (-6, 6) for x in (x0, x1)]
    return b"".join(
        TRIANGLE.pack(*points[a], *points[b], *points[c], *normal * 3, red, 0, 0, 1, 0.2, 0)
        for a, b, c in ((0, 1, 2), (2, 1, 3))
    )


def raster(library, *meshes):
    objects = []
    offset = 0
    for data in meshes:
        count = len(data) // TRIANGLE.size
        objects.append({"offset": offset, "count": count})
        offset += count
    return motion.Raster(library, SIZE, objects, b"".join(meshes))


def warp(library, meshes, before, after, history=GRAY):
    with raster(library, *meshes) as engine:
        engine.advance(before)
        engine.advance(after)
        return engine.warp(history)


def reason(result, xy=(16, 16)):
    return motion.REASONS[result.reason.getpixel(xy)]


def test_rigid_motion_camera_and_bilinear(library):
    history = GRAY.copy()
    for x in range(32):
        for y in range(32):
            history.putpixel((x, y), (4 * x, 4 * y, 5))
    # f=16 and z=4. Object moves 2 px right and 1 px up. Camera follows by 0.5 px.
    result = warp(library, [plane()], frame(1), frame(2, pose(0.5, 0.25), eye=0.125), history)
    assert result.source(16, 16) == pytest.approx([14.5, 17])
    assert result.color.getpixel((16, 16)) == (58, 68, 5)
    assert result.moving.getpixel((16, 16)) == 255
    assert reason(result) == "risk"  # The specular reflection rotates with the view.
    assert reason(result, (0, 16)) == "outside"


def test_rotation_and_changing_focal_length(library):
    result = warp(library, [plane()], frame(1), frame(2, pose(angle=math.pi / 2), tangent=0.5))
    # Invert a quarter turn, then shrink center-relative screen offsets by half.
    assert result.source(20, 12) == pytest.approx([17.25, 17.75])
    assert reason(result, (20, 12)) == "risk"


def test_near_clip_and_perspective_correct_interpolation(library):
    # z=-4+x crosses the eye plane. At x_screen=19, x_world / depth = 3.5/16.
    result = warp(library, [plane(slope=1)], frame(1, eye=0.25), frame(2))
    depth = 4 / (1 + 3.5 / 16)
    assert result.source(19, 15) == pytest.approx([19 - 4 / depth, 15])
    assert reason(result, (19, 15)) in ("risk", "quiet")
    assert result.moving.getbbox() is None


def test_disocclusion_and_both_edge_halos(library):
    meshes = [plane(), plane(z=-2, x0=-0.5, x1=0.5)]
    a, b = frame(1, pose(), pose()), frame(2, pose(), pose(5))
    result = warp(library, meshes, a, b)
    assert reason(result) == "object"
    assert result.mask("object").getpixel((16, 16)) == 255  # Unsafe control.
    assert result.mask("risk").getpixel((16, 16)) == 0
    assert reason(result, (20, 15)) == "edge"  # Prior footprint touches occluder.
    reverse = warp(library, meshes, frame(1, pose(), pose(5)), frame(2, pose(), pose()))
    assert reason(reverse, (11, 15)) == "edge"  # Current silhouette.


@pytest.mark.parametrize(
    ("foreground", "expected"),
    [
        (plane(z=-2, x0=-0.5, x1=0.5), "depth"),
        (plane(z=-2, x0=-0.5, x1=0.5, red=0.5), "material"),
    ],
)
def test_self_occlusion_after_camera_translation(library, foreground, expected):
    # Same instance. Parallax shifts the foreground twice as far as the back plane.
    result = warp(library, [plane() + foreground], frame(1), frame(2, eye=2))
    assert reason(result, (8, 16)) == expected


def test_corner_normal_seam_and_history_contrast(library):
    mesh = plane(x1=0) + plane(x0=0, normal=(0.6, 0, 0.8))
    result = warp(library, [mesh], frame(1), frame(2))
    assert reason(result, (15, 16)) == "normal"
    history = GRAY.copy()
    history.putpixel((16, 16), (255, 255, 255))
    result = warp(library, [plane()], frame(1), frame(2), history)
    assert reason(result) == "risk"


def test_counterexample_unchanged_geometry_and_changed_light(library):
    frames = [frame(i) for i in range(1, 4)]
    images = [GRAY, Image.new("RGB", SIZE, "white"), Image.new("RGB", SIZE, "white")]
    with raster(library, plane()) as engine:
        summary, rows = motion.evaluate(engine, frames, lambda i: images[i - 1])
    arms = summary["arms"]
    assert arms["fresh"]["max_temporal_mae"] == arms["fresh"]["max_tile_mae"] == 0
    assert arms["quiet"]["reused_rgb_mae"] == pytest.approx(155 / 510)
    assert arms["visible"]["transition_coverage"] == arms["hold_visible"]["transition_coverage"]
    assert arms["visible"]["moving_coverage"] is None
    assert arms["quiet"]["max_temporal_mae"] > 0.4
    assert arms["visible"]["max_tile_mae"] > 0.4
    assert summary["counterexamples"]["quiet"]["frame"] == 2
    assert rows["metrics"]["feedback"][2]["rgb_mae"] > 0
    assert rows["metrics"]["visible"][2]["rgb_mae"] == 0
    assert sum(summary["classification"].values()) == 2 * 32 * 32


def test_fail_closed_on_invalid_input(library):
    with pytest.raises(ValueError, match="triangle"):
        raster(library, plane()[:-1])
    with raster(library, plane()) as engine:
        engine.advance(frame(1))
        with pytest.raises(ValueError, match="poses"):
            engine.warp(GRAY)
        with pytest.raises(ValueError, match="adjacent"):
            engine.advance(frame(3))
        with pytest.raises(ValueError, match="Nonfinite"):
            engine.advance(frame(2, pose(x=math.nan)))
        with pytest.raises(ValueError, match="count"):
            engine.advance(frame(2, pose(), pose()))


def test_matched_control_and_refresh_after_occlusion(library):
    # A moving planar ramp exposes the same radiance in its own coordinates.
    # The foreground stripe disappears after frame one. Its old RGB is poison.
    frames = [frame(1, pose(), pose()), frame(2, pose(0.25), pose(5))]

    def render(number):
        image = GRAY.copy()
        for x in range(32):
            value = 255 if number == 1 and 12 <= x < 20 else 8 * (x + 2 - number)
            image.paste((value,) * 3, (x, 0, x + 1, 32))
        return image

    with raster(library, plane(), plane(z=-2, x0=-0.5, x1=0.5)) as engine:
        summary, detail = motion.evaluate(engine, frames, render)
    arms = summary["arms"]
    assert arms["visible"]["moving_reused_rgb_mae"] == 0
    assert arms["hold_visible"]["moving_reused_rgb_mae"] == pytest.approx(8 / 255)
    assert 0 < arms["visible"]["moving_coverage"] < arms["raw"]["moving_coverage"]
    assert arms["raw"]["max_tile_mae"] > 0
    assert summary["excluded_rgb_mae"]["raw_minus_visible"] > 0
    assert summary["counterexamples"]["visibility_reject"]["reason"] == "object"
    assert detail["counts"][0]["object"] > 0


def test_world_normal_change_on_rigid_plate(library):
    # Same local face, 0.15 radian tilt around its center at world z=-4.
    c, s = math.cos(0.15), math.sin(0.15)
    before = [*pose()[:11], -4]
    after = [c, 0, -s, 0, 1, 0, s, 0, c, 0, 0, -4]
    result = warp(library, [plane(z=0)], frame(1, before), frame(2, after))
    assert reason(result) == "normal"


def test_cli_pair_integrity_and_unseen_current_frame(library, tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(motion, "SIZE", SIZE)
    output = tmp_path / "result"
    monkeypatch.setattr(
        sys, "argv", ["anchor_motion", str(tmp_path), str(library), str(output), "--stop", "3"]
    )
    events = []
    original_warp, original_reference = motion.Raster.warp, motion.reference

    def record_warp(engine, prior):
        events.append(("warp", engine.frame))
        return original_warp(engine, prior)

    def record_open(root, shot, row):
        events.append(("load", row["frame"]))
        return original_reference(root, shot, row)

    def tiny_inputs(root, shot):
        cycles = root / f"cycles{shot}"
        cycles.mkdir()
        writes = []
        for i in range(1, 4):
            path = cycles / f"frame_{i:04d}.png"
            Image.new("RGB", SIZE, (20 * i, 0, 0)).save(path)
            writes.append({"sha256": motion.digest(path), "frame": i})
        scene = {
            "objects": [{"offset": 0, "count": 2}],
            "frames": [frame(i) for i in range(1, 4)],
        }
        return scene, plane(), writes, {}

    monkeypatch.setattr(motion, "inputs", tiny_inputs)
    monkeypatch.setattr(motion, "reference", record_open)
    monkeypatch.setattr(motion.Raster, "warp", record_warp)
    motion.main()
    assert (
        events
        == [
            ("load", 1),
            ("warp", 2),
            ("warp", 2),
            ("load", 2),
            ("warp", 3),
            ("warp", 3),
            ("load", 3),
        ]
        * 2
    )
    assert str(tmp_path) not in (output / "summary.json").read_text()
    summary = motion.read(output / "summary.json")
    assert set(summary["shots"]) == {"original", "edit"}
    for shot, result in summary["shots"].items():
        assert result["detail_sha256"] == motion.digest(output / f"{shot}.json")
        assert result["costs"]["raster"]["calls"] == 3
        assert result["costs"]["predict"]["calls"] == 2
        assert result["arms"]["fresh"]["whole_tile_fraction"] == 0
        assert result["arms"]["hold"]["whole_tile_fraction"] == 1
    with pytest.raises(ValueError, match="hash"):
        original_reference(tmp_path, "edit", {"sha256": "bad", "frame": 2})
    with pytest.raises(FileExistsError):
        motion.main()


def test_wide_sensor_camera_roll_and_eye_translation(library):
    # At 32x18 the pixel focal length is 16 on both axes. Camera roll maps
    # current center-relative (4.5, -2.5) to (-2.5, -4.5) before translation.
    size = (32, 18)
    after = frame(2)
    after["camera"][8:] = [0, 1, 0, 0, -1, 0, 0, 0]
    with motion.Raster(library, size, [{"offset": 0, "count": 2}], plane()) as engine:
        engine.advance(frame(1, eye=0.25))
        engine.advance(after)
        result = engine.warp(Image.new("RGB", size, "white"))
    assert result.source(20, 6) == pytest.approx([12, 4])
    assert result.moving.getbbox() is None
    assert result.mask("risk").getpixel((20, 6)) == 255


def test_camera_misses_and_behind_eye(library):
    result = warp(library, [plane(z=4)], frame(1), frame(2))
    assert result.mask("object").getbbox() is None
    assert reason(result) == "miss"
    hidden = pose()
    hidden[11] = 8
    result = warp(library, [plane()], frame(1, hidden), frame(2))
    assert reason(result) == "outside"
    assert result.mask("risk").getbbox() is None
