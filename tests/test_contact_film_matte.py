"""Procedural depth and shutter controls. No plate or other experiment required."""

import importlib.util
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "contact_film" / "matte.py"
spec = importlib.util.spec_from_file_location("contact_film_matte", SOURCE)
matte = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matte)


@pytest.fixture(scope="module", autouse=True)
def one_thread():
    previous = cv2.getNumThreads()
    cv2.setNumThreads(1)
    yield
    cv2.setNumThreads(previous)


def _scene(center, travel, *, behind=False, nail=True, slope=0.1):
    """Expose a curved silhouette moving horizontally at constant velocity."""
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    plate = rgb[352:768, 1120:1760]
    plate[:] = (226, 158, 156)
    plate[265:355, :565] = (74, 73, 70)
    plate[355:, :565] = (106, 57, 25)
    cv2.ellipse(plate, (310, 278), (73, 19), 0, 0, 360, (203, 157, 64), -1)

    y, x = np.ogrid[:416, :640]
    distance = x - (center + 0.0008 * (y - 255) ** 2 + slope * (y - 255))
    coverage = (distance / travel + 0.5).clip(0, 1)
    if behind:
        coverage[265:, :565] = 0
    finger = np.full_like(plate, (218, 148, 130))
    if nail:
        finger[distance >= 96] = (243, 212, 204)
    alpha = coverage[..., None]
    plate[:] = np.rint(plate * (1 - alpha) + finger * alpha)
    return rgb, distance, coverage


@pytest.mark.parametrize("center, travel", [(205, 1), (292, 48), (355, 22), (405, 8)])
def test_known_coverage_protects_the_interior_and_keeps_the_reveal(center, travel):
    rgb, distance, truth = _scene(center, travel)
    rgb.flags.writeable = False
    hold = matte.foreground(rgb)

    assert hold.shape == (416, 640) and hold.dtype == np.float32
    assert np.isfinite(hold).all() and 0 <= hold.min() <= hold.max() <= 1
    assert np.all(hold[truth == 1] == 1)
    assert np.all(hold[distance < -travel / 2 - 16] == 0)
    assert np.all(np.diff(hold, axis=1) >= 0)
    assert np.all(((hold > 0) & (hold < 1)).any(axis=1))
    # Bound the area lost to the conservative feather, in pixels per row.
    assert np.abs(hold - truth).sum() / len(hold) < 6 + travel / 4


def test_softness_follows_the_exposure_and_has_no_history():
    sharp = _scene(310, 4)[0]
    blurred = _scene(310, 45)[0]
    first = matte.foreground(sharp)
    second = matte.foreground(blurred)
    assert np.sum((second > 0) & (second < 1)) > 3 * np.sum((first > 0) & (first < 1))
    assert not matte.foreground(_scene(310, 4, behind=True)[0]).any()
    np.testing.assert_array_equal(first, matte.foreground(sharp))


def test_noisy_reveal_with_opposite_slope():
    rng = np.random.default_rng(72)
    visible = []
    for center in (185, 310, 420):
        rgb, _, truth = _scene(center, 32, slope=-0.4)
        crop = rgb[352:768, 1120:1760]
        crop[:] = (crop + rng.normal(0, 8, crop.shape)).clip(0, 255)
        hold = matte.foreground(rgb)
        assert np.all(hold[truth == 1] == 1)
        visible.append((1 - hold[250:315, 245:375]).mean())
    full, partial, clear = visible
    assert full == 0 and 0.25 < partial < 0.75 and clear == 1


def test_depth_requires_both_nail_and_interrupted_metal():
    # The very same colours behind an intact bracket fool a colour-only key.
    behind, _, _ = _scene(280, 12, behind=True)
    in_front, _, _ = _scene(280, 12)
    assert np.array_equal(behind[:600], in_front[:600])
    assert not matte.foreground(behind).any()
    assert matte.foreground(in_front)[310, 350] == 1
    # A missing nail is a known limit even if a warm shape crosses the tip.
    assert not matte.foreground(_scene(280, 12, nail=False)[0]).any()
    behind[:] = (234, 190, 185)
    assert not matte.foreground(behind).any()


def test_reflection_inside_the_silhouette_cannot_open_a_hole():
    rgb, _, _ = _scene(264, 20)
    rgb[620:635, 1430:1540] = (95, 95, 95)
    hold = matte.foreground(rgb)
    assert (hold[268:283, 310:420] == 1).all()


def test_rejects_rescaled_or_non_byte_input():
    for invalid in (np.zeros((416, 640, 3), np.uint8), np.zeros((1080, 1920, 3), np.float32)):
        with pytest.raises(ValueError, match="uint8 RGB"):
            matte.foreground(invalid)
