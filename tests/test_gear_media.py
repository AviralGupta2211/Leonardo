import pytest
from PIL import Image

from experiments.gear_media import check, error


def test_media_settings():
    row = {
        "project_sha256": "project",
        "moving": True,
        "height": 360,
        "samples": 16,
        "seed": 37,
        "gpu_denoise_requested": True,
        "frame_count": 3,
        "probe": True,
        "process_wall_s": 1,
    }
    check(row, "project", "repair", 16, 360, True)
    for key, value in [
        ("project_sha256", "other"),
        ("seed", 38),
        ("frame_count", 2),
        ("gpu_denoise_requested", False),
        ("probe", False),
        ("height", 720),
    ]:
        with pytest.raises(ValueError):
            check({**row, key: value}, "project", "repair", 16, 360, True)


def test_error_is_display_code_mean():
    a = Image.new("RGB", (5, 5))
    b = Image.new("RGB", (5, 5), (150, 120, 30))
    assert error(a, a) == 0
    assert error(a, b) == 100
