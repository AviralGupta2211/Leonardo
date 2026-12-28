"""Synthetic registration, light and holdout controls for the native insert tile."""

import importlib
import math

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
attach = importlib.import_module("experiments.contact_film.attach")

# The projected pixel centre is (320, 250) after the wall offset.
POSE = {
    "source": 7,
    "x": 1440,
    "y": 603.75,
    "width": 0.75 * 320 * 10.076 / (1.052 * 15),
    "roll_deg": 0,
    "active": True,
}


def _card():
    # Hidden cyan must never tint the boundary, even at fractional coverage.
    rgba = np.full((180, 320, 4), (0, 65535, 65535, 0), np.uint16)
    rgba[78:102, 112:208] = (65535, 32768, 0, 65535)
    return rgba


def test_transfer_curve_known_values_and_all_byte_codes():
    codes = np.array([0, 0.04045, 0.05, 0.5, 1])
    np.testing.assert_allclose(
        attach.linear(codes), [0, 0.003130805, 0.003935940, 0.214041140, 1], atol=1e-8
    )
    np.testing.assert_allclose(
        attach.display(np.array([-1, 0.0031308, 0.18, 0.5, 2])),
        [0, 0.040449936, 0.46135613, 0.73535698, 1],
        atol=1e-8,
    )
    steps = np.arange(256, dtype=np.float32) / 255
    restored = attach.display(attach.linear(steps))
    np.testing.assert_array_equal(np.rint(restored * 65535), np.arange(256) * 257)


@pytest.mark.parametrize("scale", [0.5, 0.75])
def test_projection_of_offset_half_alpha_card_and_shutter_moments(scale):
    rgba = np.roll(_card(), (-8, 20), axis=(0, 1))
    rgba[rgba[..., 3] > 0, 3] = 32768
    rgba.flags.writeable = False
    pose = {**POSE, "width": POSE["width"] * scale / 0.75}
    y, x = np.ogrid[:416, :640]
    x, y = x - (320 + 20 * scale), y - (250 - 8 * scale)

    def moments(trail):
        light, alpha = attach.registered(rgba, pose, 1.2, trail)
        assert alpha.shape == (416, 640) and light.shape == (416, 640, 3)
        assert np.isfinite(light).all() and 0 <= alpha.min() <= alpha.max() <= 0.501
        assert alpha.sum() == pytest.approx(96 * 24 * scale**2 * 32768 / 65535, abs=0.05)
        assert np.max(abs(light[alpha > 0.001] - [1, 0.2140482, 0])) < 2e-6
        weights = alpha.astype(float) / alpha.sum()
        assert abs((weights * x).sum()) < 0.05 and abs((weights * y).sum()) < 0.05
        return np.array([(weights * term).sum() for term in (x * x, x * y, y * y)])

    still = moments((0, 0))
    # A rectangular aperture and a uniform line exposure each add length²/12.
    # Allow pixel sampling and the finite number of shutter samples.
    size = np.array([96, 24]) * scale
    np.testing.assert_allclose(still[[0, 2]], size**2 / 12 + 1.2**2, atol=0.25)
    np.testing.assert_allclose(moments((9, -6)) - still, np.array([81, -54, 36]) / 12, atol=0.35)


def test_native_motion_uses_adjacent_observations_even_across_a_cut():
    tracks = [{"i": i, "valid": True, "x": i**2, "y": 20 - 6 * i} for i in range(7)]
    edits = [{"source": i} for i in (0, 4, 6)]
    assert attach.motion(edits, 0, tracks) == (0.5, -3)
    assert attach.motion(edits, 1, tracks) == (4, -3)
    assert attach.motion(edits, 2, tracks) == (5.5, -3)
    tracks[3]["valid"] = False
    assert attach.motion(edits, 1, tracks) == (0, 0)
    tracks[5]["i"] = 6
    with pytest.raises(ValueError, match="native timing"):
        attach.motion(edits, 1, tracks)


def test_gold_excludes_hidden_material_and_falls_back_with_insufficient_support():
    rgb = np.full((16, 32, 3), (0.8, 0.6, 0.2), np.float32)
    alpha = np.ones(rgb.shape[:2], np.float32)
    hand = np.zeros_like(alpha)
    alpha[:, :8] = 0
    hand[:, 16:24] = 0.5
    hand[:, 24:] = 1
    fit = {"light_available": False}
    exposure, level, samples = attach.gold(rgb, hand, alpha, fit)
    assert samples == 16 * (8 + 8 * 0.25)
    assert level == pytest.approx(0.299 * 0.8 + 0.587 * 0.6 + 0.114 * 0.2)
    np.testing.assert_allclose(exposure, level / 0.645, atol=1e-6)

    rgb[:, :8] = rgb[:, 24:] = (1, 0.85, 0.1)
    np.testing.assert_array_equal(attach.gold(rgb, hand, alpha, fit)[0], exposure)
    rgb[:, 8:24] = 0.7  # Neutral metal supplies no gold reference.
    exposure, level, samples = attach.gold(rgb, hand, alpha, fit)
    assert level == 0.48 and samples == 0
    np.testing.assert_allclose(exposure, 0.48 / 0.645)
    for light, limit in ((0.1, 0.40), (0.95, 1.21)):
        measured = {"light_available": True, "light_scale": light}
        exposure, level, samples = attach.gold(rgb, hand, alpha, measured)
        assert level == light and samples == 0
        np.testing.assert_allclose(exposure, limit)


def test_local_light_follows_broad_contrast_without_copying_a_hard_edge():
    rgb = np.full((12, 128, 3), (0.45, 0.31, 0.1), np.float32)
    rgb[:, 64:] = (0.95, 0.78, 0.24)
    alpha = np.ones(rgb.shape[:2], np.float32)
    fit = {"light_available": True, "light_scale": 0.645}
    exposure, level, samples = attach.gold(rgb, np.zeros_like(alpha), alpha, fit)
    assert level == 0.645 and samples == alpha.size
    line = exposure[6]
    assert line[0] < 0.9 < line[63] < line[64] < 1.05 < line[-1]
    assert np.abs(np.diff(line)).max() < 0.02


def test_contact_band_follows_roll_and_stays_below_the_mount():
    # A solid footprint isolates the direction and reach of the shadow.
    alpha = np.ones((416, 640), np.float32)
    level = attach.contact(alpha, 320, 250, 150, 0)
    rolled = attach.contact(alpha, 320, 250, 150, math.radians(6))
    assert not level[:248].any() and not level[285:].any()
    assert level[260, 320] == pytest.approx(0.45)
    assert rolled[250, 250] > 0.4 and rolled[250, 390] == 0
    assert rolled[282, 250] == 0 and rolled[282, 390] > 0.4


def test_simple_blends_half_white_in_linear_light():
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    card = _card()
    card[78:102, 112:208] = (65535, 65535, 65535, 32768)
    tile, layers, stats = attach.finish(rgb, card, POSE, (4, -3), simple=True)
    np.testing.assert_allclose(tile[250, 320], 0.73535698 * 65535, atol=1)
    assert stats["sigma"] == 0.44 and stats["trail"] == [0, 0]
    assert stats["noise"] == 0 and not layers["Shadow"].any()
    np.testing.assert_array_equal(layers["Visible"], layers["Coverage"])


def test_measured_light_grain_and_reversible_ruby_edit():
    # A known edge below uniform gold supplies all three optical estimates.
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    crop = rgb[352:768, 1120:1760]
    crop[:] = (156, 124, 55)
    crop[276:] = 65
    crop[:] = cv2.GaussianBlur(crop, (0, 0), 1.3)
    card = _card()
    card[78:102, 112:208, :3] = (65535, 0, 0)
    rest = {**POSE, "active": False}
    before, layers, stats = attach.finish(rgb, card, rest, (0, 0))
    assert stats["fit"]["available"] and stats["sigma"] == pytest.approx(1.3, abs=0.15)
    light = (0.299 * 156 + 0.587 * 124 + 0.114 * 55) / 255
    assert stats["light"] == pytest.approx(light)
    assert layers["Light"][250, 320] == pytest.approx(light / (0.645 * 1.25))
    # Within solid red, the added grain should be common to all channels.
    core = np.s_[248:253, 295:346]
    patch = before[core].astype(float) / 257
    # The unpressed ruby receives a warm key plus the small ambient floor.
    expected = (np.array([1, 0, 0]) + 0.0045) * [1.12, 1.02, 0.65] * (light / 0.645) ** 2.02
    np.testing.assert_allclose(patch.mean((0, 1)), attach.display(expected) * 255, atol=0.15)
    np.testing.assert_allclose(patch.std((0, 1)), 0.2, atol=0.05)
    assert np.ptp(patch[..., 0] - patch[..., 1]) < 0.05

    pressed, _, _ = attach.finish(rgb, card, POSE, (0, 0))
    assert np.all(pressed[core][..., 0] > before[core][..., 0])
    np.testing.assert_array_equal(pressed[..., 1:], before[..., 1:])
    restored, _, _ = attach.finish(rgb, card, rest, (0, 0))
    np.testing.assert_array_equal(restored, before)


def test_soft_crossing_protects_insert_grain_and_shadow_including_faint_tails():
    rgb = np.full((1080, 1920, 3), (64, 80, 96), np.uint8)
    # Known 28-pixel exposure ramp and a pale strip further inside the occluder.
    truth = np.clip(0.5 + (np.arange(640) - 320) / 28, 0, 1)
    crop = rgb[352:768, 1120:1760]
    crop[:] = np.rint((1 - truth[:, None]) * [64, 80, 96] + truth[:, None] * [218, 148, 130])
    crop[:, 440:] = (244, 212, 203)
    rgb.flags.writeable = False
    old = crop.astype(np.uint16) * 257
    card = _card()
    tile, layers, stats = attach.finish(rgb, card, POSE, (4, -3))
    assert tile.shape == old.shape and tile.dtype == np.uint16
    assert set(layers) == {"Foreground", "Coverage", "Visible", "Shadow", "Light"}
    for plane in layers.values():
        assert plane.shape == old.shape[:2] and 0 <= plane.min() <= plane.max() <= 1.00001
    hand, alpha, shade = (layers[k] for k in ("Foreground", "Coverage", "Shadow"))
    assert np.all(hand[:, truth >= 0.75] == 1) and np.all(hand[:, :295] == 0)
    assert np.any((hand > 0) & (hand < 1) & (alpha > 0.9))
    np.testing.assert_allclose(layers["Visible"], alpha * (1 - hand), atol=1e-7)

    changed = np.any(tile != old, axis=2)
    assert stats["changed"] == changed.sum() > 0
    assert stats["covered"] == ((hand == 1) & (alpha > 0.01)).sum() > 0
    assert stats["leaked"] == 0 and 0 < stats["visible"] < 1
    assert not changed[(alpha == 0) & (shade == 0)].any()
    # Raw editable planes extend behind the hand. Their summed RGB effect must vanish.
    protected = np.rint(hand * 65535) == 65535
    shadow_only = (alpha == 0) & (shade > 0.01)
    for region in (alpha > 0.9, (alpha > 0) & (alpha < 0.01), shadow_only):
        assert (protected & region).any() and (changed & region & (hand == 0)).any()
    np.testing.assert_array_equal(tile[protected], old[protected])
    assert np.all(tile[shadow_only & (hand == 0)] < old[shadow_only & (hand == 0)])
    # At the feather the shadow fades once in linear light. There is no insert
    # or grain on these pixels, so compare directly to the expected RGB16.
    edge = shadow_only & (hand > 0) & (hand < 1)
    assert edge.any()
    attenuation = 1 - shade[edge] * (1 - hand[edge])
    linear = ((crop[edge] / 255 + 0.055) / 1.055) ** 2.4
    expected = 1.055 * (linear * attenuation[:, None]) ** (1 / 2.4) - 0.055
    np.testing.assert_allclose(tile[edge], expected * 65535, atol=1)
    assert not stats["fit"]["available"] and stats["light"] == 0.48
    assert stats["sigma"] == pytest.approx(math.sqrt(1.46**2 - 3**2 / 12))
    assert stats["noise"] == 0.52 and stats["shadow_area"] > 0

    fixed, _, ref = attach.finish(rgb, card, POSE, (4, -3), simple=True)
    leaks = np.any(fixed != old, axis=2) & protected
    assert ref["leaked"] > 0 and leaks[:, truth == 1].any()


@pytest.mark.parametrize(
    "sigma,noise,travel,expected",
    [
        (1.5, 0.8, (6, 3), (math.sqrt(1.5), 0.8)),
        (0.8, 0, (0, 5), (0.6, 0.2)),
        (3, 5, (0, 0), (2, 1.6)),
    ],
)
def test_measured_blur_removes_vertical_travel_and_limits_grain(
    monkeypatch, sigma, noise, travel, expected
):
    fit = {"light_available": False, "psf_sigma_px": sigma, "noise_sigma_8bit": noise}
    monkeypatch.setattr(attach, "survey", lambda rgb, pose: fit)
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    _, layers, stats = attach.finish(rgb, _card(), POSE, travel)
    assert (stats["sigma"], stats["noise"]) == pytest.approx(expected)
    assert stats["trail"] == list(travel)
    # Check the physical spread of the projected 18-pixel strip as well as its report.
    vertical = layers["Coverage"].sum(axis=1)
    variance = np.average((np.arange(416) - 250) ** 2, weights=vertical)
    assert variance == pytest.approx(18**2 / 12 + expected[0] ** 2 + travel[1] ** 2 / 12, abs=0.3)


def test_rejects_malformed_gate_projection_and_optics():
    card = _card()
    for bad in (card[:, :-1], card[..., :3], card.astype(np.uint8)):
        with pytest.raises(ValueError, match="RGBA16"):
            attach.registered(bad, POSE, 1, (0, 0))
    for bad in ({"x": 1120}, {"y": 768}, {"width": 0}, {"width": np.nan}):
        with pytest.raises(ValueError, match="projection"):
            attach.registered(card, {**POSE, **bad}, 1, (0, 0))
    for sigma, trail in (
        (np.nan, (0, 0)),
        (0, (0, 0)),
        (4.1, (0, 0)),
        (1, (14, 0)),
        (1, (0, np.inf)),
    ):
        with pytest.raises(ValueError, match="optics"):
            attach.registered(card, POSE, sigma, trail)
    with pytest.raises(ValueError, match="uint8 RGB"):
        attach.finish(np.zeros((416, 640, 3), np.uint8), card, POSE, (0, 0))


def test_saved_opaque_means_untouched_even_on_quantization_boundary(monkeypatch):
    rgb = np.full((1080, 1920, 3), 83, np.uint8)
    screen = np.full((416, 640), 1 - 0.46 / 65535, np.float32)
    monkeypatch.setattr(attach.matte, "foreground", lambda _: screen)
    tile, layers, stats = attach.finish(rgb, _card(), POSE, (0, 0))
    assert np.all(layers["Foreground"] == 1)
    assert np.all(tile == 83 * 257)
    assert not stats["leaked"] and not stats["changed"] and not stats["visible"]


def test_empty_projection_and_bad_vector_length_fail_before_publication():
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    with pytest.raises(ValueError, match="empty projection"):
        attach.finish(rgb, np.zeros_like(_card()), POSE, (0, 0))
    for vector in ((5,), (2, 4, 8)):
        with pytest.raises(ValueError, match="optics"):
            attach.registered(_card(), POSE, 1, vector)


@pytest.mark.parametrize("region", [(233, 263), (267, 297), (301, 331)])
def test_covered_color_cannot_tint_uncovered_insert(monkeypatch, region):
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    crop = rgb[attach.BOX]
    crop[:] = (156, 124, 55)
    crop[276:] = 65
    crop[:] = cv2.GaussianBlur(crop, (0, 0), 1.3)
    mask = np.zeros(crop.shape[:2], np.float32)
    start, stop = region
    mask[start:stop, 326:358] = 1
    monkeypatch.setattr(attach.matte, "foreground", lambda _: mask)
    assert attach.survey(rgb, POSE)["available"]
    before, planes, stats = attach.finish(rgb, _card(), POSE, (0, 0))
    assert stats["fit"]["reference_hidden"]
    assert stats["visible"] > 0
    crop[mask == 1] = (233, 157, 59)
    after, layers, report = attach.finish(rgb, _card(), POSE, (0, 0))
    np.testing.assert_array_equal(before[mask == 0], after[mask == 0])
    np.testing.assert_array_equal(after[mask == 1], crop[mask == 1].astype(np.uint16) * 257)
    for name in planes:
        np.testing.assert_array_equal(planes[name], layers[name])
    assert stats == report
