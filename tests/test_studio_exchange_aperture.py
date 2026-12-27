"""Synthetic camera transfers with a moving camera and a changing focal length."""

import csv
import math
from bisect import bisect_right

import pytest

from experiments.studio_exchange.aperture import steps

_HEADER = [
    "edit",
    "frame",
    "tick24",
    "lens",
    "x_cm",
    "y_cm",
    "z_cm",
    "fx",
    "fy",
    "fz",
    "rx",
    "ry",
    "rz",
    "ux",
    "uy",
    "uz",
    "focal_mm",
    "width_mm",
    "height_mm",
    "cx_px",
    "cy_px",
]
_OPTICS = [
    (36, 20.25, 960, 540),
    (32, 18, 970.25, 534.125),
    (40, 22.5, 948, 540),
    (24, 13.5, 960, 547.5),
    (48, 27, math.nextafter(960, 0), math.nextafter(540, 600)),
]


def _tracks(frames=96, first=_OPTICS[0]):
    cuts = (
        ([1, 37, 73], [1, 40, 73])
        if frames == 96
        else ([1, 61, 133, 205, 277], [1, 65, 133, 205, 277])
    )
    rows = [_HEADER.copy()]
    for edit, starts in zip(("Original", "Revision"), cuts, strict=True):
        for frame in range(1, frames + 1):
            lens = bisect_right(starts, frame)
            pose = [frame / 10, -2, 3, 1, 0, 0, 0, 1, 0, 0, 0, 1]
            optics = first if lens == 1 else _OPTICS[lens - 1]
            rows.append([edit, frame, frame - 1, f"Lens{lens:02}", *pose, 30 + frame / 8, *optics])
    return rows


def _write(tmp_path, rows):
    path = tmp_path / "keys.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    return path


@pytest.mark.parametrize(("frames", "count"), [(96, 3), (360, 5)])
def test_centered_render_recovers_off_axis_projection(tmp_path, frames, count):
    rows = _tracks(frames)
    result = steps(_write(tmp_path, rows))
    assert list(result) == [f"Lens{i:02}" for i in range(1, count + 1)]
    assert result["Lens01"] == {
        "width_px": 1920,
        "height_px": 1080,
        "width_mm": 36.0,
        "height_mm": 20.25,
        "left_px": 0.0,
        "top_px": 0.0,
    }
    for row in rows[1:]:
        crop = result[row[3]]
        focal, width, height, cx, cy = row[-5:]
        assert crop.keys() == result["Lens01"].keys()
        for axis, size, mm, principal, origin, slope in (
            ("width", 1920, width, cx, crop["left_px"], 0.12),
            ("height", 1080, height, cy, crop["top_px"], -0.08),
        ):
            pixels, aperture = crop[axis + "_px"], crop[axis + "_mm"]
            assert type(pixels) is int and pixels % 2 == 0 and size <= pixels <= 2 * size
            assert type(aperture) is float and type(origin) is float
            assert aperture / pixels == pytest.approx(mm / size, abs=1e-16)
            if principal == size / 2:
                assert (pixels, aperture, origin) == (size, mm, 0)
            else:
                assert 3 <= min(origin, pixels - size - origin) < 4
            centered = pixels / 2 + focal * slope * pixels / aperture
            expected = principal + focal * slope * size / mm
            assert centered - origin == pytest.approx(expected, abs=1e-12)


def test_fractional_and_integer_offsets_are_independent(tmp_path):
    result = steps(_write(tmp_path, _tracks(360)))
    xy, x, y, tiny = (result[f"Lens{i:02}"] for i in range(2, 6))
    assert (xy["width_px"], xy["height_px"]) == (1948, 1098)
    assert (xy["left_px"], xy["top_px"]) == (3.75, 14.875)
    assert (x["width_px"], x["left_px"]) == (1950, 27)
    assert (y["height_px"], y["top_px"]) == (1102, 3.5)
    assert (tiny["width_px"], tiny["height_px"]) == (1928, 1088)
    assert tiny["left_px"] == 4 + math.ulp(960)
    assert tiny["top_px"] == 4 - math.ulp(540)


def test_rounds_outward_even_if_subtraction_would_drop_fraction(tmp_path):
    below = math.nextafter(100, 0)
    crop = steps(_write(tmp_path, _tracks(first=(36, 20.25, below, below))))["Lens01"]
    assert (crop["width_px"], crop["height_px"]) == (3648, 1968)


def test_guard_fits_exact_double_size(tmp_path):
    crop = steps(_write(tmp_path, _tracks(first=(36, 20.25, 3, 1077))))["Lens01"]
    assert crop == {
        "width_px": 3840,
        "height_px": 2160,
        "width_mm": 72.0,
        "height_mm": 40.5,
        "left_px": 1917.0,
        "top_px": 3.0,
    }


@pytest.mark.parametrize(
    "optics",
    [
        (36, 20.25, 2.999, 540),
        (36, 20.25, math.nextafter(3, 0), 540),
        (36, 20.25, 960, math.nextafter(3, 0)),
        (36, 20.25, 960, 1077.001),
        (36, 20, 960, 540),
        (0, 0, 960, 540),
        (-36, -20.25, 960, 540),
        (1.6e308, 9e307, 3, 540),
    ],
)
def test_rejects_unsupported_aperture(tmp_path, optics):
    with pytest.raises(ValueError):
        steps(_write(tmp_path, _tracks(first=optics)))


@pytest.mark.parametrize(
    "optics",
    [(32, 18, 960, 540), (36, 20.25, math.nextafter(960, 0), 540), (36, 20.25, 960, 540.5)],
)
def test_rejects_conflicting_optics_in_revision(tmp_path, optics):
    rows = _tracks()
    rows[96 + 39][-4:] = optics
    with pytest.raises(ValueError, match="Lens01"):
        steps(_write(tmp_path, rows))


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("edit", "Revision"),
        ("frame", 0),
        ("tick24", 1),
        ("lens", "Lens00"),
        ("lens", "Lens1"),
        ("x_cm", "1_2"),
        ("fz", "NaN"),
        ("ry", "-Inf"),
        ("uz", "1e999"),
        ("focal_mm", 0),
        ("width_mm", ""),
        ("height_mm", "NaN"),
        ("cx_px", "Inf"),
        ("cy_px", "invalid"),
    ],
)
def test_rejects_invalid_sample(tmp_path, field, bad):
    rows = _tracks()
    rows[1][_HEADER.index(field)] = bad
    with pytest.raises(ValueError):
        steps(_write(tmp_path, rows))


def test_rejects_damaged_csv(tmp_path):
    rows = _tracks()
    for invalid in ([], rows[:1], rows[:-1], rows + [rows[-1]]):
        with pytest.raises(ValueError):
            steps(_write(tmp_path, invalid))
    for index in (0, 1):
        invalid = rows.copy()
        invalid[index] = rows[index] + ["extra"]
        with pytest.raises(ValueError):
            steps(_write(tmp_path, invalid))
    path = _write(tmp_path, rows)
    with path.open("a", encoding="utf-8") as stream:
        stream.write('"unfinished')
    with pytest.raises(ValueError):
        steps(path)
