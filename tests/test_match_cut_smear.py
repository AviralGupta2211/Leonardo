"""Synthetic exposures only. Integrate translated images independently with OpenCV."""

import importlib

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
smear = importlib.import_module("experiments.match_cut.smear")


def surface():
    y, x = np.mgrid[:64, :84]
    plate = np.full(y.shape, 96, dtype=np.float32)
    plate[(y >= 21 + x // 25) & (y < 27 + x // 25)] = 205
    plate[(y >= 33) & (y < 38)] = 25
    plate[(y >= 42) & (y < 44)] = 160
    return cv2.GaussianBlur(plate, (9, 9), 1.15)


def expose(image, shift, trail):
    result = np.zeros_like(image)
    for fraction in (np.arange(80) + 0.5) / 80 - 0.5:
        matrix = np.float32([[1, 0, 0], [0, 1, shift + fraction * trail]])
        result += cv2.warpAffine(image, matrix, image.shape[::-1], borderMode=cv2.BORDER_REPLICATE)
    return result / 80


@pytest.mark.parametrize(("shift", "trail"), [(0, 7), (2.25, -5.5), (-2.5, 0)])
def test_shift_and_projected_trail_are_separate(shift, trail):
    reference = surface()
    rng = np.random.default_rng(5)
    observed = 0.74 * expose(reference, shift, trail) + 24 + rng.normal(0, 0.7, reference.shape)
    fit = smear.estimate(reference, observed)
    assert fit.accepted == fit.strips == 12
    assert fit.shift_px == pytest.approx(shift, abs=0.25)
    assert fit.trail_px == pytest.approx(abs(trail), abs=0.5)
    assert fit.errors[abs(trail)] < 0.5
    assert fit.errors[abs(trail)] < 0.25 * fit.errors[10.0]


def test_split_translation_cannot_create_a_false_static_surface():
    reference = surface()
    left = expose(reference, -2, 0)
    right = expose(reference, 2, 0)
    left[:, 42:] = right[:, 42:]
    assert smear.estimate(reference, left) is None


def test_fast_neighbour_cannot_set_the_mount_exposure():
    # Same frame-to-frame displacement. The high contrast surface moves
    # independently during the shutter. Include a global translation control.
    mount = surface() * 0.5
    arm = surface()
    still = np.hstack((mount, arm))
    action = np.hstack((expose(mount, -2, 3), expose(arm, -2, 10)))
    cut = mount.shape[1]
    local = smear.estimate(still[:, :cut], action[:, :cut])
    other = smear.estimate(still[:, cut:], action[:, cut:])
    assert local.shift_px == other.shift_px == -2
    assert local.trail_px == pytest.approx(3, abs=0.5)
    assert other.trail_px == pytest.approx(10, abs=0.5)
    assert local.errors[3] < local.errors[10] and other.errors[3] > other.errors[10]
    assert smear.estimate(still, action) is None
    translated = smear.estimate(still, expose(still, -2, 0))
    assert translated.shift_px == -2
    assert translated.trail_px == 0


def test_reversal_can_smear_even_with_equal_endpoints():
    # Traverse the same horizontal interval twice. A difference of endpoint
    # positions would predict no blur. The exposure integrates both passes.
    reference = surface().T.copy()
    observed = np.zeros_like(reference)
    offsets = np.linspace(-3, 3, 60)
    for dx in np.r_[offsets, offsets[::-1]]:
        matrix = np.float32([[1, 0, dx], [0, 1, 0]])
        observed += cv2.warpAffine(reference, matrix, reference.shape[::-1])
    fit = smear.estimate(reference.T, (observed / 120).T)
    assert fit.shift_px == 0
    assert fit.trail_px == pytest.approx(6, abs=0.5)
    assert fit.errors[6] < 0.1 * fit.errors[0]


def test_mask_excludes_reference_halo_and_occluding_surface():
    ref = surface()
    obs = expose(ref, 1, 4)
    obs[:, :28] = expose(ref, 1, 9)[:, :28]
    clean = np.ones(ref.shape, dtype=bool)
    clean[:, :28] = False
    clean[1, 30] = False
    fit = smear.estimate(ref, obs, clean=clean)
    assert fit.accepted == 7
    assert fit.trail_px == pytest.approx(4, abs=0.5)
    clean[:, 28:42] = False
    assert smear.estimate(ref, obs, clean=clean) is None


def test_diagonal_trial_resolves_slope_but_not_time_direction():
    ref = surface()
    ref[24:42, 33:48] = 220
    obs = np.zeros_like(ref)
    for t in np.linspace(-0.5, 0.5, 101):
        motion = np.float32([[1, 0, 1 + 4 * t], [0, 1, -1 + 6 * t]])
        obs += cv2.warpAffine(ref, motion, ref.shape[::-1])
    probe = 0.8 * obs[12:-12, 12:-12] / 101 + 10
    before = probe.copy()
    right = smear.trial_rmse(ref, probe, (4, 6))
    assert right == pytest.approx(smear.trial_rmse(ref, probe, (-4, -6)), abs=1e-4)
    assert right < 0.25 * smear.trial_rmse(ref, probe, (4, -6))
    assert right < 0.25 * smear.trial_rmse(ref, probe, (0, 0))
    np.testing.assert_array_equal(probe, before)
    assert smear.trial_rmse(ref, np.zeros_like(probe), (4, 6)) is None
    with pytest.raises(ValueError):
        smear.trial_rmse(ref, probe, (0, 20))
    with pytest.raises(ValueError):
        smear.trial_rmse(ref, probe, (np.inf, 0))


def test_unsupported_or_truncated_fits_are_not_sharp_measurements():
    ref = surface()
    assert smear.estimate(ref, np.full_like(ref, 100)) is None
    assert smear.estimate(ref, expose(ref, 6, 2)) is None
    assert smear.estimate(ref, expose(ref, 0, 15)) is None
    assert smear.estimate(ref, 255 - ref) is None
    ramp = np.tile(np.arange(64)[:, None], (1, 42))
    assert smear.estimate(ramp, ramp) is None
    periodic = np.tile([30, 30, 180, 180], (42, 16)).T
    assert smear.estimate(periodic, periodic) is None


def test_coverage_measures_each_edge_before_pooling():
    y, x = np.mgrid[:64, :42]
    alpha = (y >= 18 + x // 2).astype(np.float32)
    assert smear.edge_sigma(alpha) == 0
    soft = cv2.GaussianBlur(alpha, (1, 15), 0, sigmaY=1.6)
    assert smear.edge_sigma(soft) == pytest.approx(1.6, abs=0.01)
    assert smear.edge_sigma(1 - soft) == pytest.approx(1.6, abs=0.01)
    assert smear.edge_sigma(expose(soft, 0, 6)) > 2.3
    ringing = soft.copy()
    ringing[-3] -= 0.002
    for invalid in (soft[:21], soft * 0.8, np.vstack((soft, 1 - soft)), ringing):
        with pytest.raises(ValueError):
            smear.edge_sigma(invalid)


def test_invalid_crops_fail_explicitly():
    ref = surface()
    for invalid in (ref[:-1], ref[:, :, None], ref * np.nan, ref * 2):
        with pytest.raises(ValueError):
            smear.estimate(ref, invalid)
    with pytest.raises(ValueError):
        smear.estimate(ref, ref, clean=ref)
    with pytest.raises(ValueError):
        smear.estimate(ref[:14], ref[:14])
    with pytest.raises(ValueError):
        smear.estimate(ref, ref, search_px=0)
