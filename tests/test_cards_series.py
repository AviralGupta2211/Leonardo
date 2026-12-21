"""Analytic card edges and sparse RGB delivery on synthetic scenes."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from experiments import cards_series, paper_scene

SOURCE = Path(__file__).resolve().parents[1] / "experiments/cards.cpp"


@pytest.fixture(scope="module")
def renderer(tmp_path_factory):
    if not shutil.which("c++"):
        pytest.skip("needs C++17")
    binary = tmp_path_factory.mktemp("cards") / "renderer"
    subprocess.run(["c++", "-std=c++17", SOURCE, "-o", binary], check=True)
    return binary


def single_frame(renderer, row, width=32, height=18):
    proc = subprocess.run(
        [renderer, "series", str(width), str(height)],
        input=(row + "\n").encode("ascii"),
        capture_output=True,
        check=True,
    )
    assert json.loads(proc.stderr)["frames"] == 1
    assert len(proc.stdout) == 3 * width * height
    return Image.frombytes("RGB", (width, height), proc.stdout)


def test_coverage_in_linear_light(renderer):
    # At z=10 one world unit is one pixel. The card spans [16.5,20) x [9.5,13).
    image = single_frame(renderer, "0 0 50 0 0 40 2 2 0 0 0 0 1 2.25 2.25 10 3.5 3.5 255 128 0 0")
    assert image.getpixel((15, 10)) == (0, 0, 0)
    assert image.getpixel((17, 10)) == (158, 77, 0)
    # sRGB(0.34 * coverage * linear(ink)). Blending displayed reds gives 79 and 40.
    assert image.getpixel((16, 10)) == (115, 54, 0)
    assert image.getpixel((17, 9)) == (115, 54, 0)
    assert image.getpixel((16, 9)) == (82, 37, 0)


@pytest.mark.parametrize(
    ("green_x", "expected"),
    [
        (0.375, (115, 115, 0)),  # Disjoint halves, no blue ground visible.
        (0.25, (82, 115, 82)),  # Green hides half the red and leaves 1/4 ground.
    ],
)
def test_two_cards_inside_one_pixel(renderer, green_x, expected):
    # Red fills the left half. At z=30 the green card projects at twice the scale.
    row = (
        "0 0 50 0 0 40 2 2 0 0 0 255 2 "
        "0.25 0.5 10 0.5 1 255 0 0 0 "
        f"{green_x} 0.25 30 0.25 0.5 0 255 0 0"
    )
    image = single_frame(renderer, row)
    assert image.getpixel((16, 9)) == expected
    assert image.getpixel((16, 8)) == (0, 0, 158)


def test_half_pixel_clips_only_after_integration(renderer):
    # Centered square light with half-side / distance = 1/2. The white card
    # receives 0.34 + 5 * 4/pi * atan(1/sqrt(5))/sqrt(5) = 1.53728 linear.
    row = "0 0 50 0.125 0.25 40 10 10 5 0 0 0 1 0.125 0.25 30 0.25 0.5 255 255 255 0"
    image = single_frame(renderer, row)
    assert image.getpixel((16, 9)) == (227, 227, 227)


@pytest.mark.parametrize(
    ("mode", "energy", "pattern"),
    [
        ("exact", 0, 0),
        ("series", 0, 1),
        ("series", 200, 0),  # Gain bound exceeds 2 on the card alone.
    ],
)
def test_reject_unsupported_request(renderer, mode, energy, pattern):
    row = f"0 0 50 0 0 40 2 2 {energy} 0 0 0 1 0 0 30 1 1 255 0 0 {pattern}\n"
    proc = subprocess.run(
        [renderer, mode, "32", "18"], input=row.encode("ascii"), capture_output=True, check=False
    )
    assert proc.returncode > 0
    assert not proc.stdout
    assert proc.stderr


@pytest.fixture
def scene(tmp_path):
    path = tmp_path / "motion.json"
    path.write_text(
        json.dumps(
            {
                "name": "moving card",
                "camera": [[0, 0, 10]] * 2,
                "light": [[1, -1, 6, 2, 2, 8]] * 2,
                "ground": "#234567",
                "layers": [
                    {
                        "id": "card",
                        "motion": [[-2, 0, 1, 2, 1], [2, 0, 1, 2, 1]],
                        "color": "#ffc080",
                        "pattern": 0,
                    }
                ],
            }
        )
    )
    return path


def test_reject_pattern_before_rendering(scene, tmp_path):
    data = json.loads(scene.read_bytes())
    data["layers"][0]["pattern"] = 1
    scene.write_text(json.dumps(data))
    out = tmp_path / "probe"
    with pytest.raises(ValueError, match="pattern"):
        cards_series.render(scene, tmp_path / "unused", out, height=360, probe=True)
    assert not out.exists()


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_ground_only_has_no_layer_minimum(renderer, scene, tmp_path):
    data = json.loads(scene.read_bytes())
    data["layers"] = []
    scene.write_text(json.dumps(data))
    out = tmp_path / "ground"
    cards_series.render(scene, renderer, out, height=360, probe=True)
    assert json.loads((out / "receipt.json").read_text())["minimum_visible_fraction"] is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_sparse_frame_order_and_receipt(renderer, scene, tmp_path):
    frames = [1, 48, 96]
    source = scene.read_bytes()
    data = json.loads(source)
    rows = [paper_scene.sample(data, frame) for frame in frames]
    expected = [single_frame(renderer, row, 640, 360).tobytes() for row in rows]
    assert len(set(expected)) == 3

    out = tmp_path / "probe"
    cards_series.render(scene, renderer, out, height=360, probe=True)
    paths = [out / f"frame_{frame:04d}.png" for frame in frames]
    assert sorted(out.glob("*.png")) == paths
    assert (out / "linear-display.rgb").read_bytes() == b"".join(expected)
    for path, rgb in zip(paths, expected, strict=True):
        with Image.open(path) as png:
            assert (png.format, png.mode, png.size) == ("PNG", "RGB", (640, 360))
            assert png.tobytes() == rgb

    receipt = json.loads((out / "receipt.json").read_bytes())
    assert receipt["frames"] == frames
    assert receipt["phases"]["frames"] == 3
    assert (receipt["width"], receipt["height"]) == (640, 360)
    assert receipt["minimum_visible_fraction"] == 1
    assert receipt["source_sha256"] == sha(source)
    assert receipt["payload_sha256"] == sha("".join(row + "\n" for row in rows).encode("ascii"))
    assert receipt["executable_sha256"] == sha(renderer.read_bytes())
    assert receipt["raw_sha256"] == sha(b"".join(expected))
    assert receipt["png_sha256"] == [sha(path.read_bytes()) for path in paths]
