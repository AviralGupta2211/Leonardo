from math import cos, sin, tau

import pytest
from PIL import Image, ImageDraw

from experiments.phase_observer import compact, observe

CAM = [[1, 0, 0, 0], [0, 16 / 9, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def model():
    return {
        "module": 0.04,
        "wheels": [{"id": "test", "phase": 0, "teeth": 20, "center": [0, 0], "omega": tau}],
    }


def picture(offset):
    image = Image.new("RGB", (640, 360), (10, 10, 10))
    pts = []
    for i in range(20):
        for phase, radius in [(-0.5, 0.35), (-0.32, 0.35), (-0.2, 0.44), (0.2, 0.44), (0.32, 0.35)]:
            a = (i + phase + offset) * tau / 20
            pts.append((320 + radius * 320 * cos(a), 180 - radius * 320 * sin(a)))
    ImageDraw.Draw(image).polygon(pts, fill=(210, 170, 140))
    return image


@pytest.mark.parametrize(
    ("shift", "result"), [(0, "aligned"), (0.35, "slip"), (-0.29, "slip"), (1, "aligned")]
)
def test_reads_wrapped_phase(shift, result):
    row = observe(picture(shift), CAM, model(), 1)[0]
    assert row["decision"] == result
    assert abs(row["error"] - (shift - round(shift))) < 0.04


def test_flat_abstains_and_keeps_only_nominal_inputs():
    full = model()
    full["wheels"][0].update(profile="discard", path="private")
    assert compact(full) == model()
    row = observe(Image.new("RGB", (640, 360)), CAM, compact(full), 96)[0]
    assert row["decision"] == "unknown"
    assert row["amplitude"] == 0.0


def test_unsupported_image():
    with pytest.raises(ValueError):
        observe(Image.new("L", (640, 360)), CAM, model(), 1)
