"""Synthetic camera controls. The source basis uses three complex plane rotations."""

import cmath
import csv
import importlib
import io
import json
import math
import struct

import pytest

from experiments.cine_camera import verify

_LENGTHS = {
    "Forge": {"Original": (36, 36, 24), "Revision": (39, 33, 24)},
    "Iris": {"Original": (60, 72, 72, 72, 84), "Revision": (64, 68, 72, 72, 84)},
}


def _single(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def _rotate(vector, angles):
    roll, pitch, yaw = (cmath.rect(1, math.radians(a)) for a in angles)
    x, y, z = vector
    yz = complex(y, z) / roll
    xz = complex(x, yz.imag) * pitch
    xy = complex(xz.real, yz.real) * yaw
    return xy.real, xy.imag, xz.imag


def _case(film="Forge", edit="Original", *, telephoto=False):
    stream = io.StringIO()
    stream.write(
        "edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
        "focal_mm,width_mm,height_mm,cx_px,cy_px\n"
    )
    writer = csv.writer(stream, lineterminator="\n")
    shots = []
    for name, lengths in _LENGTHS[film].items():
        start = 0
        for number, length in enumerate(lengths, 1):
            lens = f"Lens{number:02}"
            width = 32.0 + 4 * number
            cx, cy = 960.123 - 30 * number, 540.25 + 11 * number
            if telephoto:
                width, cx, cy = 36.0, 960.0, 540.0
            height = width * 9 / 16
            keys = []
            for tick in range(start, start + length):
                # Cross yaw +180 smoothly, then reset at the cut. Include a near-polar shot.
                yaw = 178.0 + tick / 4 if number == 1 else -158.0 + tick / 8
                pitch = 89.89 if number == 2 else -27.0 + tick / 25
                angles = (17.0 - tick / 19, pitch, yaw)
                position = (tick / 7 - 5, 12.125 - tick / 3, number * 30.3)
                focal = 40.1 + tick / 21
                if telephoto:
                    angles = position = (0.0, 0.0, 0.0)
                    focal = 720.0
                axes = [_rotate(axis, angles) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
                writer.writerow(
                    (
                        name,
                        tick + 1,
                        tick,
                        lens,
                        *position,
                        *axes[0],
                        *axes[1],
                        *axes[2],
                        focal,
                        width,
                        height,
                        cx,
                        cy,
                    )
                )
                keys.append([tick, *map(_single, (*position, *angles, focal))])
            if name == edit:
                shots.append(
                    {
                        "lens": lens,
                        "start": start,
                        "stop": start + length,
                        "filmback": [width * 7 / 5, height * 7 / 5],
                        "crop": [1344 - cx, 756 - cy],
                        "keys": keys,
                    }
                )
            start += length
    plan = {
        "film": film,
        "edit": edit,
        "frames": start,
        "fps": 24,
        "raster": [2688, 1512],
        "shots": shots,
    }
    return stream.getvalue().encode(), plan


@pytest.fixture
def example():
    return _case()


@pytest.mark.parametrize("film", ["Forge", "Iris"])
@pytest.mark.parametrize("edit", ["Original", "Revision"])
def test_every_sample_and_cut(film, edit):
    data, plan = _case(film, edit)
    before = json.dumps(plan)
    report = verify.check(data, plan)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert json.dumps(plan) == before
    assert (report["film"], report["edit"]) == (film, edit)
    assert report["frames"] == sum(_LENGTHS[film][edit])
    assert report["shots"] == len(_LENGTHS[film][edit])
    assert report["steps"] == report["frames"] - report["shots"]
    assert report["landmarks"] == 9 * report["frames"]
    assert 0 < report["max_projection_px"] < 0.02
    assert 0 <= report["worst_tick"] < report["frames"]
    assert 0 < report["max_position_cm"] < 1e-4
    assert 0 < report["max_angle_deg"] < 1e-4
    assert 0 < report["max_focal_mm"] < 1e-5
    assert report["max_channel_step_deg"] == pytest.approx(0.25)
    assert report["max_step_error_deg"] < 1e-4
    assert report["max_step_error_cm"] < 1e-4


def test_last_tick_radial_pixel_limit_before_angle_limit():
    data, plan = _case(telephoto=True)
    row = plan["shots"][-1]["keys"][-1]
    row[5:7] = [_single(0.000019)] * 2
    report = verify.check(data, plan)
    assert report["worst_tick"] == 95
    # Near the optical axis the first-order shift is focal_px * angular error in radians.
    shift = 38400 * math.radians(row[5]) * math.sqrt(2)
    assert report["max_projection_px"] == pytest.approx(shift, rel=0.002)
    # Both components remain below 0.02 px, but the combined displacement exceeds it.
    row[5:7] = [_single(0.000022)] * 2
    with pytest.raises(ValueError, match=r"Projection.*tick 95"):
        verify.check(data, plan)


def test_opposite_turns_contribute_to_step_error():
    data, plan = _case(telephoto=True)
    lines = data.decode().splitlines()
    yaw = _single(0.00001)
    for index in (2, 98):  # Tick 1 in each edit
        row = lines[index].split(",")
        row[7:16] = [
            str(v) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for v in _rotate(axis, (0, 0, yaw))
        ]
        lines[index] = ",".join(row)
    plan["shots"][0]["keys"][1][6] = -yaw
    report = verify.check(("\n".join(lines) + "\n").encode(), plan)
    assert report["max_step_error_deg"] == pytest.approx(2 * yaw)


def test_tiny_roll_exceeds_angle_limit_even_with_negligible_pixel_shift():
    data, plan = _case(telephoto=True)
    plan["shots"][0]["keys"][3][4] = _single(0.00011)
    with pytest.raises(ValueError, match="Angular drift"):
        verify.check(data, plan)


def test_single_precision_static_readback(example):
    data, plan = example
    for shot in plan["shots"]:
        for field in ("filmback", "crop"):
            shot[field] = list(map(_single, shot[field]))
    report = verify.check(data, plan)
    assert 0 < report["max_filmback_mm"] < 1e-5
    assert 0 < report["max_crop_px"] < 1e-4


def test_focal_and_gate_errors_preserving_field_of_view(example):
    data, plan = example
    shot = plan["shots"][0]
    shot["filmback"] = [x * 2 for x in shot["filmback"]]
    for key in shot["keys"]:
        key[7] *= 2
    with pytest.raises(ValueError, match="focal"):
        verify.check(data, plan)


def test_opencv_pinhole_oracle():
    pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    np = importlib.import_module("numpy")
    cv2 = importlib.import_module("cv2")
    angles = (31.25, -18.0, 123.5)
    delta = _rotate((210.0, 52.0, -23.0), angles)
    pixel = verify._project(delta, verify._basis(*angles), 44.0, (50.4, 28.35), (301.125, 300.25))
    # OpenCV takes right, down, depth. Use the original gate and shifted principal point.
    f = 1920 * 44 / 36
    intrinsic = np.array([[f, 0, 1042.875], [0, f, 455.75], [0, 0, 1]])
    image, _ = cv2.projectPoints(
        np.array([[52.0, 23.0, 210.0]]), np.zeros(3), np.zeros(3), intrinsic, None
    )
    assert pixel == pytest.approx(image[0, 0], abs=1e-9)


@pytest.mark.parametrize(
    "field, value",
    [
        ("edit", "Revision"),
        ("film", "Iris"),
        ("film", []),
        ("frames", 96.0),
        ("fps", 25),
        ("raster", [2688.0, 1512]),
        ("raster", [1920, 1080]),
        ("shots", []),
        ("extra", True),
    ],
)
def test_wrong_timeline_or_schema(example, field, value):
    data, plan = example
    plan[field] = value
    with pytest.raises(ValueError):
        verify.check(data, plan)


@pytest.mark.parametrize(
    "field, value",
    [
        ("lens", "Lens02"),
        ("start", False),
        ("stop", 35),
        ("stop", 37),
        ("crop", [384.0, 216.0]),
        ("crop", [413.877, 204.749]),
        ("crop", [413.877, float("nan")]),
        ("filmback", [36.0, 20.25]),
        ("filmback", [50.4, 28.3501]),
        ("filmback", [50.4]),
        ("distortion", []),
    ],
)
def test_bad_cut_lens_or_static_channels(example, field, value):
    data, plan = example
    plan["shots"][0][field] = value
    with pytest.raises(ValueError):
        verify.check(data, plan)


@pytest.mark.parametrize("fault", ["reverse", "retime", "omit", "repeat", "missing", "extra"])
def test_time_and_channel_faults(example, fault):
    data, plan = example
    keys = plan["shots"][1]["keys"]
    if fault == "reverse":
        keys.reverse()
    elif fault == "retime":
        keys[:] = [[a[0], *b[1:]] for a, b in zip(keys, reversed(keys), strict=True)]
    elif fault == "omit":
        keys.pop()
    elif fault == "repeat":
        keys[-1] = keys[-2]
    elif fault == "missing":
        keys[-1].pop()
    else:
        keys[-1].append(1.0)
    with pytest.raises(ValueError):
        verify.check(data, plan)


@pytest.mark.parametrize(
    "channel, value",
    [
        (0, True),
        (0, 1.0),
        (1, 0),
        (2, None),
        (3, 1e100),
        (4, math.nan),
        (5, math.inf),
        (6, 178.25 + 1e-10),
        (7, -math.inf),
    ],
)
def test_invalid_numeric_channels(example, channel, value):
    data, plan = example
    plan["shots"][0]["keys"][1][channel] = value
    with pytest.raises(ValueError):
        verify.check(data, plan)


@pytest.mark.parametrize("channel", range(1, 8))
def test_units_reflection_and_sign(example, channel):
    data, plan = example
    row = plan["shots"][1]["keys"][4]
    row[channel] = _single(row[channel] * (0.01 if channel in (1, 3, 7) else -1))
    with pytest.raises(ValueError):
        verify.check(data, plan)


def test_whole_turn_hidden_from_projection(example):
    data, plan = example
    plan["shots"][0]["keys"][18][6] -= 360
    with pytest.raises(ValueError, match="Discontinuous"):
        verify.check(data, plan)


def test_wrong_source_addresses_and_nonfinite_data(example):
    data, plan = example
    for bad in (
        data.decode(),
        data + b"\n",
        data.replace(b"tick24", b"seconds"),
        data.replace(b"Revision,1,0,Lens01", b"Revision,1,0,Lens02"),
        data.replace(b"Original,37,36,", b"Original,37,35,"),
        data.replace(b"Original,1,0,Lens01,-5.0,", b"Original,1,0,Lens01,nan,"),
    ):
        with pytest.raises(ValueError):
            verify.check(bad, plan)


def test_midpoint_flip_can_hide_from_projection():
    data, plan = _case(telephoto=True)
    key = plan["shots"][1]["keys"][6]
    assert key[0] == 42
    key[4:7] = [180.0, 180.0, 180.0]
    for axis, before in zip(verify._basis(*key[4:7]), verify._basis(0, 0, 0), strict=True):
        assert axis == pytest.approx(before)
    assert verify._basis(90, 90, 90)[0][2] == pytest.approx(1)
    with pytest.raises(ValueError, match="singular"):
        verify.check(data, plan)


def test_full_revolution_at_cut_is_outside_contract():
    data, plan = _case(telephoto=True)
    for key in plan["shots"][2]["keys"]:
        key[4] = 360.0
    with pytest.raises(ValueError, match="principal"):
        verify.check(data, plan)
