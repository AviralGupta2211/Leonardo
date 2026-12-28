"""Analytic controls for geometry and optics, independent of any film or USD runtime."""

import importlib
import json
import math

import pytest

np = pytest.importorskip("numpy")
audit = importlib.import_module("experiments.shutter_exchange.audit")


def _scene(count=2, points=((0.0, 0.0, -4.0),), dtype=np.float64):
    return (
        np.tile(np.array(points, dtype=dtype), (count, 1, 1)),
        np.tile(np.eye(4, dtype=dtype), (count, 1, 1)),
        np.full(count, 30, dtype=dtype),
    )


def test_all_vertices_and_reference_visibility_have_separate_peaks():
    # 30 mm at 4 m gives 400 px/m. Vertex 1 enters from beyond the right edge,
    # vertex 2 stays above the image and vertex 3 exits on the right.
    points = ((0, 0, -4), (2.5, 0, -4), (0, 2, -4), (2.3975, 0, -4))
    reference = _scene(points=points)
    actual = _scene(points=points)
    actual[0][-1, :, :2] += np.array([[3, 4], [-128, 0], [0, 12], [7, 0]]) / 400
    result = audit.measure(np.array([0.79, 24.21]), reference, actual)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["samples"] == 2
    assert result["vertices"] == 8
    assert result["in_view"] == 4
    assert result["entered_view"] == result["left_view"] == 1
    assert result["pixel"] == pytest.approx(128)
    assert result["visible_px"] == pytest.approx(7)
    assert result["rms_px"] == pytest.approx(math.sqrt((25 + 128**2 + 144 + 49) / 8))
    assert result["world_um"] == pytest.approx(320_000)
    assert result["worst"] == result["worst_world"] == [24.21, 1]
    assert result["lens_mm"] == result["camera_m"] == result["basis"] == 0


def test_empty_reference_view_still_measures_every_point():
    reference = _scene(points=((0, -2, -4),))
    result = audit.measure(np.array([1.0, 2.0]), reference, _scene())
    assert result["in_view"] == 0
    assert result["visible_px"] is None
    assert result["pixel"] == 800
    assert result["rms_px"] == pytest.approx(800)
    assert result["worst"] == [1.0, 0]


def test_image_edges_and_depth_endpoints():
    # At 4 metres the half extents are exactly 2.4 m horizontally and 1.35 m vertically.
    points = (
        (-2.4, 0, -4),
        (2.4, 0, -4),
        (0, 1.35, -4),
        (0, -1.35, -4),
        (0, 0, -0.001),
        (0, 0, -40),
    )
    src, dst = _scene(points=points), _scene(points=points)
    dst[0][:, :4, 0] += np.array([1, 4, 2, 8]) / 400
    result = audit.measure(np.array([1.0, 2.0]), src, dst)
    assert result["in_view"] == 8
    assert result["visible_px"] == pytest.approx(2)
    assert result["pixel"] == pytest.approx(8)


@pytest.mark.parametrize("offset", [1e-200, 1e160])
def test_rms_of_finite_pixel_displacements_does_not_require_representable_squares(offset):
    dst = _scene(points=((offset, 0, -4),))
    result = audit.measure(np.array([1.0, 2.0]), _scene(), dst)
    assert result["rms_px"] == pytest.approx(400 * offset, abs=0, rel=1e-12)


def test_camera_roll_and_stale_lens_in_world_coordinates():
    # Looking along world +Y, up +Z, from (2, -1, 1). The point starts 200 px
    # right and 100 px up. Roll 90 degrees and double the focal length.
    src = _scene(points=((2.5, 3, 1.25),), dtype=np.float32)
    src[1][:, :3, 3] = (2, -1, 1)
    src[1][:, :3, :3] = ((1, 0, 0), (0, 0, -1), (0, 1, 0))
    dst = tuple(a.astype(np.float64) for a in src)
    dst[1][-1, :3, :3] = ((0, -1, 0), (0, 0, -1), (1, 0, 0))
    dst[2][-1] = 60
    result = audit.measure(np.array([1.0, 1.21]), src, dst)
    # The returned point is now 200 px right and 400 px down.
    assert result["pixel"] == result["visible_px"] == 500
    assert result["worst"] == [1.21, 0]
    assert result["lens_mm"] == 30
    assert result["basis"] == 1
    assert result["camera_m"] == result["world_um"] == 0


def test_stale_camera_translation_alone_moves_the_image_one_pixel():
    points, _, lenses = _scene(3, dtype=np.float32)
    poses = np.tile(np.eye(4), (3, 1, 1))
    stale = poses.copy()
    poses[1, :3, 3] = (0.0015, 0.002, 0)
    for array in (points, poses, stale, lenses):
        array.flags.writeable = False
    src, dst = (points, poses, lenses), (points, stale, lenses)
    result = audit.measure(np.array([4.0, 4.125, 4.21]), src, dst)
    assert result["camera_m"] == pytest.approx(0.0025)
    assert result["pixel"] == pytest.approx(1)
    assert result["rms_px"] == pytest.approx(1 / math.sqrt(3))
    assert result["worst"] == [4.125, 0]
    assert result["world_um"] == result["lens_mm"] == result["basis"] == 0


def test_interpolated_camera_needs_an_affine_inverse_on_both_sides():
    src = _scene(points=((0, 0.25, -4),))
    dst = tuple(a.copy() for a in src)
    # The midpoint of two Y rotations with cos=24/25 and sin=+/-7/25.
    # Local depth becomes 4 / 0.96, so the vertical offset shrinks from 100 to 96.
    dst[1][1, :3, :3] = np.diag([0.96, 1, 0.96])
    for reference, actual in ((src, dst), (dst, src)):
        result = audit.measure(np.array([1.0, 1.5]), reference, actual)
        assert result["pixel"] == pytest.approx(4)
        assert result["basis"] == pytest.approx(0.04)


def test_synchronised_scale_error_is_invisible_in_the_image():
    src = _scene(points=((2, 1, -2),), dtype=np.float32)
    src[1][:, :3, 3] = (1, 2, 2)
    dst = tuple(a.copy() for a in src)
    dst[0][-1] *= 2
    dst[1][-1, :3, 3] *= 2
    result = audit.measure(np.array([1.0, 2.0]), src, dst)
    assert result["pixel"] == result["visible_px"] == result["rms_px"] == 0
    assert result["camera_m"] == 3
    assert result["world_um"] == 3_000_000
    assert result["worst_world"] == [2.0, 0]
    assert result["worst"] == [1.0, 0]


def test_quarter_frame_delay_passes_at_centres_and_fails_between_them():
    times = np.linspace(1, 2, 5)
    src, dst = _scene(len(times)), _scene(len(times))
    src[0][1, 0, 0] = 0.01
    dst[0][2, 0, 0] = 0.01
    centres = audit.measure(times[::4], tuple(a[::4] for a in src), tuple(a[::4] for a in dst))
    assert centres["pixel"] == centres["world_um"] == 0
    full = audit.measure(times, src, dst)
    assert full["pixel"] == 4
    assert full["world_um"] == 10_000
    assert full["worst"] == [1.25, 0]


@pytest.mark.parametrize(
    "times",
    [
        [1.0, 2.0],
        np.array([1, 2], dtype=np.float32),
        np.ma.array([1.0, 2.0]),
        np.array([[1.0, 2.0]]),
        np.array([1.0]),
        np.array([1.0, 1.0]),
        np.array([2.0, 1.0]),
        np.array([0.789, 1.0]),
        np.array([1.0, 24.211]),
        np.array([1.0, np.nan]),
        np.array([1.0, np.inf]),
    ],
)
def test_invalid_times(times):
    with pytest.raises(ValueError, match="times"):
        audit.measure(times, _scene(), _scene())


@pytest.mark.parametrize(
    "bad",
    [
        list(_scene()),
        _scene()[:2],
        _scene(1),
        _scene(points=((0, 0, -4), (1, 0, -4))),
        (np.empty((2, 0, 3)), *_scene()[1:]),
        (np.empty((2, 1, 2)), *_scene()[1:]),
        (np.zeros((2, 3)), *_scene()[1:]),
        (_scene()[0], np.eye(4)[None], _scene()[2]),
        (*_scene()[:2], np.ones((2, 1))),
        (np.ma.array(_scene()[0]), *_scene()[1:]),
        (_scene()[0], _scene()[1].astype(np.int64), _scene()[2]),
        (*_scene()[:2], np.ones(2, dtype=np.float16)),
    ],
)
def test_invalid_batch_or_dropped_samples(bad):
    with pytest.raises(ValueError):
        audit.measure(np.array([1.0, 2.0]), _scene(), bad)


@pytest.mark.parametrize(
    "channel, location, value",
    [
        (0, (1, 0, 0), np.nan),
        (1, (1, 0, 3), np.inf),
        (1, (1, 3, 0), 1e-10),
        (1, (1, 3, 3), 2),
        (1, (1, 0, 0), 0),
        (1, (1, 0, 0), -1),
        (1, (1, 1, 1), 100),
        (2, 1, 0),
        (2, 1, -30),
        (2, 1, np.nan),
        (2, 1, np.finfo(np.float64).max),
    ],
)
def test_invalid_values_in_either_batch(channel, location, value):
    good, bad = _scene(), _scene()
    bad[channel][location] = value
    for reference, actual in ((good, bad), (bad, good)):
        with pytest.raises(ValueError):
            audit.measure(np.array([1.0, 2.0]), reference, actual)


@pytest.mark.parametrize("scale", [0.5, 2.0])
def test_uniform_camera_basis_scale_cannot_pass_by_cancelling_in_projection(scale):
    bad = _scene(points=((0.5, 0.25, -4),))
    bad[1][1, :3, :3] *= scale
    with pytest.raises(ValueError, match="rotation"):
        audit.measure(np.array([1.0, 1.5]), _scene(points=((0.5, 0.25, -4),)), bad)


@pytest.mark.parametrize("depth", [-1, 0, 0.00099, 40.001])
def test_even_offscreen_vertices_must_be_in_depth_range(depth):
    good, bad = _scene(), _scene()
    bad[0][1, 0] = (500, 0, -depth)
    for reference, actual in ((good, bad), (bad, good)):
        with pytest.raises(ValueError, match="depth"):
            audit.measure(np.array([1.0, 2.0]), reference, actual)


def test_finite_inputs_cannot_produce_infinite_micrometres():
    bad = _scene()
    bad[0][1, 0, 0] = bad[1][1, 0, 3] = 1e303
    with pytest.raises(ValueError):
        audit.measure(np.array([1.0, 2.0]), _scene(), bad)
