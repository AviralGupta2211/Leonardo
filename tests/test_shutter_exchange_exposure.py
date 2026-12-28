"""Synthetic controls for public ribbon exposure, without a host or renderer."""

import importlib
import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
exposure = importlib.import_module("experiments.shutter_exchange.exposure")
kinetic = importlib.import_module("experiments.shutter_exchange.kinetic")
samples = importlib.import_module("experiments.shutter_exchange.samples")


def test_kinetic_identity_and_lost_subframe_motion():
    _, times = samples.grid()
    truth = kinetic.sample(times)
    centres = kinetic.sample(samples.CENTRES)
    faces = kinetic.faces()
    for array in (times, faces, *truth, *centres):
        array.setflags(write=False)

    exact = exposure.measure(times, truth, truth, faces, centres)
    assert json.loads(json.dumps(exact, allow_nan=False)) == exact
    assert exact["frames"] == 24 and exact["exposed"] == 24 * 14
    assert exact["size"] == [1920, 1080] and exact["shutter"] == [-0.21, 0.21]
    assert exact["edge_pixels"] > 0
    moving = exact["moving"]
    assert moving["edge_mae"] == moving["peak"] == moving["absolute_error_px"] == 0
    assert moving["area_px"] == exact["reference"]["area_px"]
    assert moving["binary_area_range_px"] == exact["reference"]["binary_area_range_px"]
    assert len(moving["area_px"]) == 24
    assert exact["held"]["edge_mae"] > 0 and exact["held"]["peak"] > 0

    # Lose all motion between centres, including the camera and focal channels.
    frozen = samples.take(centres, np.rint(times).astype(int) - 1)
    lost = exposure.measure(times, truth, frozen, faces, centres)
    assert lost["moving"] == lost["held"] == exact["held"]
    assert lost["edge_pixels"] == exact["edge_pixels"]


def _rectangle(count):
    # A 48 mm lens at 2.5 m maps 1/1024 m to exactly one pixel. The ribbon
    # fills columns [920, 1000) and rows [536, 544) with no centre ties.
    x, y = np.meshgrid(np.arange(-40, 41), np.arange(-4, 5), indexing="ij")
    xyz = np.column_stack((x.ravel() / 1024, y.ravel() / 1024, np.full(x.size, -2.5)))
    return (
        np.broadcast_to(xyz.astype(np.float32), (count, 729, 3)),
        np.tile(np.eye(4), (count, 1, 1)),
        np.full(count, 48.0),
    )


def test_interval_widths_common_swept_edges_and_full_frame_disagreement():
    train, times = samples.grid()
    reference, returned = _rectangle(len(times)), _rectangle(len(times))
    # Frame one shifts right one pixel in both short end intervals, frame
    # two in one regular interval. Each shift changes two eight-pixel columns.
    first, last, regular = np.searchsorted(train, [0.79, 1.1875, 2.0])
    reference[1][[first, last, regular], 0, 3] = -1 / 1024
    # A lens fault in the gap is invisible. A shift during the entire third
    # exposure is outside the reference sweep, but must still cost 32 pixels.
    returned[2][last + 1] = 24
    returned[1][np.abs(times - 3) < 0.21, 0, 3] = -2 / 1024

    result = exposure.measure(times, reference, returned, kinetic.faces(), _rectangle(24))
    assert result["edge_pixels"] == 32
    short, regular = 0.0225 / 0.42, 0.03125 / 0.42
    for arm in ("moving", "held"):
        assert result[arm]["area_px"] == [640] * 24
        assert result[arm]["binary_area_range_px"] == [640, 640]
        assert result[arm]["edge_mae"] == pytest.approx((2 * short + regular) / 2)
        assert result[arm]["peak_xy"] == [920, 536]
    assert result["held"]["peak"] == pytest.approx(2 * short)
    assert result["held"]["peak_frame"] == 1
    assert result["moving"]["peak"] == 1 and result["moving"]["peak_frame"] == 3
    expected = 16 * (2 * short + regular)
    assert result["held"]["absolute_error_px"] == pytest.approx(expected)
    assert result["moving"]["absolute_error_px"] == pytest.approx(32 + expected)


def test_binary_areas_include_gate_clipping_and_both_shot_guards():
    _, times = samples.grid()
    reference, returned = _rectangle(len(times)), _rectangle(len(times))
    returned[2][0] *= 2  # twice as wide and twice as high
    returned[1][-1, 0, 3] = 960 / 1024  # half the strip remains inside
    result = exposure.measure(times, reference, returned, kinetic.faces(), _rectangle(24))
    moving = result["moving"]
    assert result["edge_pixels"] == 0 and moving["edge_mae"] is None
    assert moving["binary_area_range_px"] == [320, 2560]
    short = 0.0225 / 0.42
    assert moving["area_px"][0] == pytest.approx(640 + 1920 * short)
    assert moving["area_px"][-1] == pytest.approx(640 - 320 * short)
    assert moving["absolute_error_px"] == pytest.approx((1920 + 960) * short)
    assert moving["peak"] == pytest.approx(short)
    assert moving["peak_frame"] == 1 and moving["peak_xy"] == [880, 532]


def test_reject_another_marker_in_the_same_interval_and_missing_boundary(monkeypatch):
    train, times = samples.grid()
    other = times.copy()
    other[1] = np.nextafter(times[1], train[2])
    batch = _rectangle(len(times))
    for bad in (other, times[:-1], times.astype(np.float32), np.ma.array(times)):
        with pytest.raises(ValueError, match="clock"):
            exposure.measure(bad, batch, batch, kinetic.faces(), _rectangle(24))

    # Preserve one marker per interval, but cause an interval to straddle close.
    train[np.searchsorted(train, 1.21)] += 1 / 3200
    monkeypatch.setattr(samples, "grid", lambda: (train, times))
    with pytest.raises(ValueError, match="boundary"):
        exposure.measure(times, batch, batch, kinetic.faces(), _rectangle(24))


def test_reject_wrong_topology_and_a_fold_hidden_inside_the_boundary():
    _, times = samples.grid()
    batch = _rectangle(len(times))
    faces = kinetic.faces()
    with pytest.raises(ValueError, match="topology"):
        exposure.measure(times, batch, batch, faces[::-1], _rectangle(24))
    points = batch[0].copy()
    points[0, 364] = points[0, 365]
    folded = (points, *batch[1:])
    with pytest.raises(ValueError, match="winding"):
        exposure.measure(times, folded, batch, faces, _rectangle(24))


def test_positive_faces_alone_cannot_certify_a_simple_projected_boundary():
    _, times = samples.grid()
    batch = _rectangle(len(times))
    points = batch[0].copy()
    # A narrowing spiral winds through more than one turn. Faces all have
    # positive signed area but the ends of the strip overlap in projection.
    angle = np.linspace(0, 2.5 * np.pi, 81)[:, None]
    radius = 80 - np.arange(9) - angle
    xy = np.stack((radius * np.cos(angle), radius * np.sin(angle)), axis=-1)
    points[0, :, :2] = xy.reshape(-1, 2) / 1024
    faces = kinetic.faces()
    a, b, c = (points[0, i, :2] for i in faces.T)
    assert np.all(np.linalg.det(np.stack((b - a, c - a), axis=1)) > 0)
    with pytest.raises(ValueError, match="intersects"):
        exposure.measure(times, batch, (points, *batch[1:]), faces, _rectangle(24))


def test_half_open_pixel_centres_and_inverse_of_blended_camera_in_held_control():
    _, times = samples.grid()
    batch = _rectangle(len(times))
    centres = _rectangle(24)
    # Shift half a pixel down and right, then up and left. Under top/left
    # inclusion only the second shift changes which pixels are covered.
    centres[1][0, :2, 3] = [-0.5 / 1024, 0.5 / 1024]
    centres[1][1, :2, 3] = [0.5 / 1024, -0.5 / 1024]
    # The mean of two opposite 60-degree Z rotations doubles each image
    # dimension when inverted. A transpose would shrink both.
    centres[1][2, :3, :3] = np.diag([0.5, 0.5, 1.0])
    held = exposure.measure(times, batch, batch, kinetic.faces(), centres)["held"]
    assert held["area_px"][:3] == [640, 640, 2560]
    assert held["peak_frame"] == 2 and held["peak_xy"] == [919, 535]
    assert held["absolute_error_px"] == 2 * (640 - 79 * 7) + 1920
