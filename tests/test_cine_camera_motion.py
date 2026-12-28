"""Synthetic camera handoffs. No host, scene or production file is needed."""

import json
import math
import struct

import pytest

from experiments.cine_camera import motion
from experiments.studio_exchange import camera_keys, media


def _export(film):
    spec = media.plan(film)
    cameras = {f"Lens{i:02}": s["name"] for i, s in enumerate(spec["shots"], 1)}
    edits = {"Original": spec["cuts"], "Revision": spec["revised"]}
    native = "Revision" if film == "Forge" else "Original"
    poses, lenses = [], []
    for frame in range(1, spec["frames"] + 1):
        transforms, optics = [], []
        for i in range(1, len(cameras) + 1):
            # Oblique studio pose with forward (0, .8, .6), right.z = -.48,
            # up.z = .64. The exporter alone converts Blender metres and Y.
            transforms.append(
                [
                    [-0.8, -0.6, 0, frame / 1000],
                    [-0.36, 0.48, 0.8, i / 10],
                    [-0.48, 0.64, -0.6, -0.125],
                    [0, 0, 0, 1],
                ]
            )
            optics.append([40 + i + frame / 10, 36, 20.25, i / 1024, i / 2048])
        poses.append(transforms)
        lenses.append(optics)
    return camera_keys.render(
        film,
        {
            "film": film,
            "fps": 24,
            "raster": [1920, 1080],
            "first_frame": 1,
            "meters_per_unit": 1,
            "cuts": edits[native],
            "native_edit": native,
            "decisions": edits,
            "cameras": cameras,
            "lens_fields": [
                "focal_mm",
                "filmback_width_mm",
                "effective_height_mm",
                "shift_x",
                "shift_y",
            ],
            "world_from_camera": poses,
            "lenses": lenses,
        },
    )


@pytest.fixture(scope="module")
def forge():
    return _export("Forge")


@pytest.fixture
def rows(forge):
    return [line.split(",") for line in forge.decode().splitlines()]


def _compile(rows):
    data = "".join(",".join(map(str, row)) + "\n" for row in rows)
    return motion.compile_plan(data.encode(), "Forge", "Original")


def _f32(value):
    return struct.unpack(">f", struct.pack(">f", value))[0]


@pytest.mark.parametrize("film", ["Forge", "Iris"])
def test_export_to_editable_tracks(film):
    data = _export(film)
    spec = media.plan(film)
    for edit, starts in (("Original", spec["cuts"]), ("Revision", spec["revised"])):
        shots = []
        for i, first in enumerate(starts, 1):
            start = first - 1
            stop = starts[i] - 1 if i < len(starts) else spec["frames"]
            angle = _f32(math.degrees(math.asin(0.6)))
            shots.append(
                {
                    "lens": f"Lens{i:02}",
                    "start": start,
                    "stop": stop,
                    "filmback": [50.4, 28.35],
                    "crop": [384 + 1.875 * i, 216 - 0.9375 * i],
                    "keys": [
                        [
                            t,
                            _f32((t + 1) / 10),
                            -10.0 * i,
                            -12.5,
                            angle,
                            angle,
                            90.0,
                            _f32(40 + i + (t + 1) / 10),
                        ]
                        for t in range(start, stop)
                    ],
                }
            )
        plan = motion.compile_plan(data, film, edit)
        assert plan == {
            "film": film,
            "edit": edit,
            "fps": 24,
            "frames": spec["frames"],
            "raster": [2688, 1512],
            "shots": shots,
        }
        assert motion.validate(json.loads(json.dumps(plan))) is None


@pytest.mark.parametrize("direction", [-1, 1])
def test_roll_and_yaw_unwrap_only_within_shot(rows, direction):
    for row in rows[1:]:
        tick = int(row[2])
        yaw = direction * (179 + 2 * tick if row[3] == "Lens01" else -179)
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        # Pitch zero, roll opposite yaw.
        row[7:16] = [c, s, 0, -c * s, c * c, s, s * s, -s * c, c]
    first, second, _ = _compile(rows)["shots"]
    for key in first["keys"]:
        expected = direction * (179 + 2 * key[0])
        assert key[4:7] == [-expected, 0, expected]
    assert second["keys"][0][4:7] == [179 * direction, 0, -179 * direction]


def test_orthogonalize_roundoff_without_changing_view(rows):
    for row in rows[1:]:
        row[7:16] = [1.000001, 0, 0, 0.000004, 1, 0, 0, 0.000003, 1]
    assert _compile(rows)["shots"][0]["keys"][0][4:7] == [0.0, 0.0, 0.0]


@pytest.mark.parametrize("pitch", [-89.5, 89.5])
def test_steep_valid_pitch_with_negative_roll(rows, pitch):
    c, s = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    for row in rows[1:]:
        row[7:16] = [c, 0, s, -s, 0, c, 0, -1, 0]
    assert _compile(rows)["shots"][0]["keys"][0][4:7] == [-90.0, pitch, 0.0]


@pytest.mark.parametrize(
    "axes",
    [
        [0, 0, 1, 0, 1, 0, -1, 0, 0],  # pole
        [0.0001, 0, -1, 0, 1, 0, 1, 0, 0.0001],  # near the other pole
        [1, 0, 0, 0, 1, 0, 0, 0, -1],  # reflection
        [1, 0, 0, 0, 1, 0, 0.001, 0, 1],  # tilted up
        [1, 0, 0, 0.001, 1, 0, 0, 0, 1],  # shear
        [1, 0, 0, 0, 1.01, 0, 0, 0, 1],  # scale
        [0, 0, 0, 0, 1, 0, 0, 0, 1],
    ],
)
def test_bad_basis(rows, axes):
    rows[1][7:16] = axes
    with pytest.raises(ValueError, match="basis|singular"):
        _compile(rows)


def test_reject_ambiguous_turn_in_unselected_handle(rows):
    # Revision alone uses Lens01 at tick 38. Its yaw would jump from +90 to -90.
    rows[1 + 96 + 38][7:16] = [0, -1, 0, 1, 0, 0, 0, 0, 1]
    with pytest.raises(ValueError, match="Discontinuous"):
        _compile(rows)


def test_turn_limit_before_channel_rounding(rows):
    turn = 90.000001
    assert _f32(turn) == 90
    for row in rows[1:]:
        yaw = math.radians(turn if int(row[2]) else 0)
        c, s = math.cos(yaw), math.sin(yaw)
        row[7:16] = [c, s, 0, -s, c, 0, 0, 0, 1]
    with pytest.raises(ValueError, match="Discontinuous"):
        _compile(rows)


@pytest.mark.parametrize(("cx", "cy", "crop"), [(1342, 754, [2, 2]), (578, 326, [766, 430])])
def test_two_pixel_support_inclusive(rows, cx, cy, crop):
    for row in rows[1:]:
        row[-4:] = [32, 18, cx, cy]
    shot = _compile(rows)["shots"][0]
    assert shot["crop"] == crop
    assert shot["filmback"] == [44.8, 25.2]


@pytest.mark.parametrize(
    ("column", "bad"),
    [(17, 0), (17, 1001), (18, 20), (19, 577.99), (19, 1342.01), (20, 325.99), (20, 754.01)],
)
def test_invalid_constant_gate(rows, column, bad):
    for row in rows[1:]:
        row[column] = bad
    with pytest.raises(ValueError, match="filmback|support"):
        _compile(rows)


@pytest.mark.parametrize(
    ("column", "bad"),
    [
        (0, "Original"),
        (1, "037"),
        (2, 37),
        (3, "Lens02"),
        (4, 1e308),
        (4, "1e-999"),
        (5, "1e999"),
        (6, "NaN"),
        (7, "1_0"),
        (8, " 0"),
        (9, "0" * 33),
        (16, -1),
        (16, 1000.000001),
        (17, 32),
        (19, 960),
    ],
)
def test_bad_unselected_row(rows, column, bad):
    rows[1 + 96 + 36][column] = bad
    with pytest.raises(ValueError):
        _compile(rows)


def test_same_lens_tick_cannot_change_between_edits(rows):
    rows[-1][4] = 123
    with pytest.raises(ValueError, match="Conflicting"):
        _compile(rows)


def test_require_complete_raw_export(forge):
    for bad in (
        forge.decode(),
        forge[:-1],
        forge + b"\n",
        forge * 2,
        b"x" * 500000,
        forge.replace(b"tick24", b"tick25"),
        forge.replace(b"Lens01,", b"Lens01,,", 1),
        forge.replace(b"Original", b"\xff", 1),
        forge.replace(b"Lens01", b"Lens02", 1),
    ):
        with pytest.raises(ValueError):
            motion.compile_plan(bad, "Forge", "Original")
    for film, edit in (("Other", "Original"), ("Forge", []), ("Forge", "original")):
        with pytest.raises(ValueError):
            motion.compile_plan(forge, film, edit)


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        (("unknown",), None),
        (("film",), []),
        (("edit",), "Revision"),
        (("fps",), 24.0),
        (("frames",), 95),
        (("raster",), [2688, 1512.0]),
        (("shots",), []),
        (("shots", 0, "other"), 1),
        (("shots", 0, "start"), False),
        (("shots", 0, "stop"), 37),
        (("shots", 0, "lens"), "Lens02"),
        (("shots", 0, "filmback"), [36.0, 18.0]),
        (("shots", 0, "crop"), [384, 216]),
        (("shots", 0, "crop", 0), 1.99),
        (("shots", 0, "crop", 1), math.nan),
        (("shots", 0, "keys"), []),
        (("shots", 0, "keys", 0), ()),
        (("shots", 0, "keys", 0, 0), False),
        (("shots", 0, "keys", 1, 0), 0),
        (("shots", 0, "keys", 0, 1), 0.1),
        (("shots", 0, "keys", 0, 2), 1e300),
        (("shots", 0, "keys", 0, 3), math.inf),
        (("shots", 0, "keys", 0, 4), -181.0),
        (("shots", 0, "keys", 0, 5), 90.0),
        (("shots", 0, "keys", 1, 6), -90.0),
        (("shots", 0, "keys", 0, 7), 0.0),
    ],
)
def test_validate_rejects_mutated_plan(forge, path, bad):
    plan = motion.compile_plan(forge, "Forge", "Original")
    target = plan
    for k in path[:-1]:
        target = target[k]
    target[path[-1]] = bad
    with pytest.raises(ValueError):
        motion.validate(plan)
