from copy import deepcopy

import pytest
from PIL import Image

from experiments.art_revision import check_pair, close
from leonardo.studio.runtime import write


def setup_pair(tmp_path, change=None):
    frames = [
        {
            "frame": i,
            "camera_position": [0.0, 0.0, float(i)],
            "camera_rotation": [1, 0, 0, 0],
            "projection": [[1, 0], [0, 1]],
            "lens_mm": 32.0,
            "world_bounds": [1, 2, 3, 4, 5, 6],
            "heroes": {"Hero.Lake": {"bottom": 0.0}},
            "sun_direction": [0, 0, -1],
        }
        for i in (1, 2)
    ]
    locations = [tmp_path / name for name in ("before", "after")]
    for corner, path in enumerate(locations):
        (path / "frames").mkdir(parents=True)
        data = deepcopy(frames)
        if corner and change:
            change(data)
        write(path / "settings.json", {"frames": 2})
        write(path / "geometry.json", {"passed": True, "frames": data})
        for i in (1, 2):
            Image.new("RGB", (64, 64), ("orange", "purple")[corner]).save(
                path / "frames" / f"frame_{i:04}.png"
            )
    return locations


def test_geometry_cannot_be_traded_for_color(tmp_path):
    def move(data):
        data[1]["camera_position"][1] += 0.02

    report = check_pair(*setup_pair(tmp_path, move), 2)
    assert report["both_bands_cooler"] and not report["geometry_stable"]
    assert report["differences"] == {"camera_position": [2]}


def test_same_geometry_and_change_in_both_bands(tmp_path):
    a, b = setup_pair(tmp_path)
    result = check_pair(a, b, 2)
    assert result["both_bands_cooler"] and result["geometry_stable"]
    assert not check_pair(b, a, 2)["both_bands_cooler"]
    with pytest.raises(ValueError):
        check_pair(a, b, 3)


def test_fields_and_tolerance():
    assert close({"a": [1.0]}, {"a": [1.000001]})
    assert not close({"a": [1.0]}, {"b": [1.0]})
    assert not close([True], [1])
