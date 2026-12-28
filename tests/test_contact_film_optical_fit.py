"""Reproducible optical controls made from RGB steps, with no production inputs."""

import importlib
import json

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
profile = importlib.import_module("experiments.contact_film.optical_fit").profile

X, Y, WIDTH = 740, 510, 152


@pytest.fixture(scope="module", autouse=True)
def _single_thread():
    previous = cv2.getNumThreads()
    cv2.setNumThreads(1)
    yield
    cv2.setNumThreads(previous)


def _plate(
    sigma=1.4,
    noise=0.0,
    gold=(192, 160, 72),
    silver=(126, 124, 118),
    center=(X, Y),
    width=WIDTH,
):
    # Separate, slightly slanted steps plus a flat metal coupon for the noise check.
    dy, dx = np.mgrid[-160:160, -160:160]
    tile = np.empty((*dy.shape, 3), np.float32)
    tile[:] = gold
    tile[dy >= 0.16 * width + 0.09 * dx] = silver
    tile[dy >= 0.38 * width + 0.09 * dx] = (52, 47, 45)
    tile[dy >= 0.48 * width + 0.09 * dx] = (162, 158, 147)
    if sigma:
        tile = cv2.GaussianBlur(tile, (0, 0), sigma)
    if noise:
        tile += np.random.default_rng(23).normal(0, noise, (*dy.shape, 1))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    x, y = center
    frame[y - 160 : y + 160, x - 160 : x + 160] = np.clip(np.rint(tile), 0, 255)
    return frame


@pytest.mark.parametrize("sigma", [0.8, 1.4, 2.2])
@pytest.mark.parametrize("noise", [0, 0.6, 2.5])
def test_recovers_known_blur_and_common_channel_noise(sigma, noise):
    result = profile(_plate(sigma, noise), X, Y, WIDTH)
    assert result["available"] and not result["uncertain"]
    assert result["psf_sigma_px"] == pytest.approx(sigma, abs=0.25)
    assert result["noise_sigma_8bit"] == pytest.approx(noise, abs=0.25)
    assert result["edge_count"] >= 12 and result["flat_count"] >= 16
    assert 0 <= result["psf_iqr_px"] < 0.8
    assert 0 <= result["noise_iqr_8bit"] < 1


def test_golden_reflection_and_neutral_carrier_change_independently():
    baseline = profile(_plate(), X, Y, WIDTH)
    shadow = profile(_plate(gold=(96, 80, 36)), X, Y, WIDTH)
    cool = profile(_plate(silver=(116, 124, 132)), X, Y, WIDTH)
    assert all(r["available"] for r in (baseline, shadow, cool))
    assert shadow["light_scale"] / baseline["light_scale"] == pytest.approx(0.5, abs=0.01)
    assert shadow["silver_scale"] == pytest.approx(baseline["silver_scale"], abs=0.001)
    assert cool["light_scale"] == pytest.approx(baseline["light_scale"], abs=0.001)
    assert cool["silver_b"] > cool["silver_g"] > cool["silver_r"]
    assert [baseline[f"gold_{c}"] for c in "rgb"] == pytest.approx([192, 160, 72], abs=1)


def test_local_read_only_json_and_independent_of_call_order():
    x, y, w = 1111, 260, 124
    rgb = _plate(1.6, 1.0, center=(x, y), width=w)
    before = rgb.copy()
    rgb.flags.writeable = False
    result = profile(rgb, np.float32(x), y, w)
    assert result["available"]
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert np.array_equal(rgb, before)
    assert not profile(rgb, X, Y, WIDTH)["available"]
    before[:100] = 255
    assert profile(before, x, y, w) == result


@pytest.mark.parametrize(
    "x, y, width",
    [
        (0, Y, WIDTH),
        (X, 1079, WIDTH),
        (X, Y, -1),
        (X, Y, 900),
        (float("nan"), Y, WIDTH),
        (X, float("inf"), WIDTH),
        (X, Y, None),
        (X, Y, float("nan")),
        (10**400, Y, WIDTH),
    ],
)
def test_implausible_observations_have_no_estimates(x, y, width):
    result = profile(_plate(), x, y, width)
    assert not result["available"] and result["uncertain"]
    assert "light_scale" not in result and "psf_sigma_px" not in result


def test_rejects_wrong_gate_wrong_order_and_lost_reference_materials():
    rgb = _plate()
    covered = rgb.copy()
    covered[:, X + 12 :] = (205, 141, 129)
    clipped = _plate(gold=(255, 194, 62))
    for bad in (
        rgb[::2],
        rgb[:, :, ::-1],
        rgb.astype(np.int16),
        covered,
        clipped,
        np.zeros_like(rgb),
    ):
        result = profile(bad, X, Y, WIDTH)
        assert result["uncertain"] and not result["available"]
        assert not any(result[k] for k in ("light_available", "noise_available", "psf_available"))
        assert "noise_sigma_8bit" not in result


def test_color_without_luma_edge_preserves_partial_evidence():
    rgb = _plate()
    rgb[: Y + 24] = (172, 128, 48)
    rgb[Y + 24 :] = 132
    result = profile(rgb, X, Y, WIDTH)
    assert result["uncertain"] and not result["available"]
    assert result["light_available"] and result["noise_available"]
    assert result["noise_sigma_8bit"] == pytest.approx(0, abs=1e-4)
    assert not result["psf_available"] and "psf_sigma_px" not in result


@pytest.mark.parametrize("sigma", [0, 7])
def test_unresolved_step_width_does_not_become_a_default(sigma):
    result = profile(_plate(sigma), X, Y, WIDTH)
    assert result["light_available"] and result["noise_available"]
    assert result["uncertain"] and not result["psf_available"]
    assert "psf_sigma_px" not in result


def test_contradictory_edge_widths_are_uncertain_even_with_many_samples():
    picture = _plate(0.8)
    picture[:, X:] = _plate(2.2)[:, X:]
    result = profile(picture, X, Y, WIDTH)
    assert result["available"] and result["uncertain"]
    assert result["edge_count"] > 20
    assert result["psf_iqr_px"] > 1


def test_striped_region_has_no_quiet_noise_sample():
    rgb = _plate()
    stripe = np.where((np.arange(1920) // 4) % 2, 90, 160)
    rgb[Y + 28 :] = stripe[:, None]
    result = profile(rgb, X, Y, WIDTH)
    assert result["light_available"]
    assert result["uncertain"] and not result["available"]
    assert result["flat_count"] == 0
    assert not result["noise_available"] and "noise_sigma_8bit" not in result
