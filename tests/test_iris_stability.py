"""Endpoint agreement, deliberately broken temporal clocks and unresolved motion."""

import pytest


@pytest.fixture(scope="module")
def kit():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from experiments.iris import stability, stability_control

    return np, stability, stability_control


def test_calibration_cards_keep_raw_and_unknown(kit):
    _, _, cards = kit
    proof = cards.run()
    assert proof["fixed"]["tracked"]["mean"] == 0
    assert proof["slide"]["raw"]["mean"] > 6
    assert proof["slide"]["tracked"]["mean"] == 0
    assert proof["flush"]["tracked"]["mean"] == 26
    phase = proof["phase"]["tracked"]
    assert (phase["row"], phase["column"], phase["mean"]) == (2, 3, 28)
    unresolved = proof["slidePlus"]
    assert unresolved["raw"]["mean"] > 25
    assert unresolved["unknown_tiles"] >= 1


def test_span_and_cut_avoid_mixing(kit):
    np, subject, _ = kit
    frames = [np.full((160, 512), i, np.uint8) for i in (19, 19, 19, 219, 219, 219)]
    proof = subject.scan(frames, [1, 4])
    assert [s["frames_tested"] for s in proof["shots"]] == [1, 1]
    assert all(s["raw"]["mean"] == 0 for s in proof["shots"])
    assert subject.scan(frames, [1])["shots"][0]["raw"]["mean"] == 50
    assert subject.scan(frames, [1, 2])["shots"][0]["coverage"] is None
    for starts in ([], [0], [1, 1], [1, 4, 3], [True], [1, 7]):
        with pytest.raises(ValueError):
            subject.scan(frames, starts)


def test_only_endpoints_determine_trust(kit):
    np, subject, _ = kit
    source = np.random.default_rng(133).integers(40, 175, (108, 200), dtype=np.uint8)
    edges = source[:100], source[8:]
    image = source[4:104]
    a = subject.curved_motion(edges[0], image, edges[1])
    b = subject.curved_motion(edges[0], image + 15, edges[1])
    assert np.array_equal(a[1], b[1])
    fixed = subject.curved_motion(image, image + 15, image)
    assert fixed[1].mean() > 0.9
    assert np.median(fixed[0][fixed[1].astype(bool)]) == pytest.approx(15, abs=0.2)


@pytest.mark.parametrize("dy,dx", [(0, 0), (-1, 0), (2, 7), (5, -6), (0, 37)])
def test_translation_at_full_pixel_phase(dy, dx, kit):
    np, subject, _ = kit
    tex = np.random.default_rng(32).uniform(30, 220, (480, 480)).astype(np.float32)

    def patch(offset):
        y, x = 96 + dy * offset, 100 + dx * offset
        return tex[y : y + 268, x : x + 240]

    result = subject.residual(patch(-1), patch(0), patch(1))
    # A crop that steps to the right moves the pictured texture to the left.
    assert result["motion"] == (-2 * dx, -2 * dy)
    assert result["tracked"] == pytest.approx(0, abs=0.01)
    assert result["coverage"] >= 0.6


def test_unknown_stays_visible(kit):
    _, subject, _ = kit
    bad = {"raw": 18.0, "tracked": None, "motion": None, "coverage": 0}
    shot = subject.summary({5: [bad], 6: [bad], 7: [bad]})
    assert shot["coverage"] == 0 and shot["tracked"] is None
    assert shot["unknown_peaks"][0]["frame"] == 5
    assert shot["raw"]["mean"] == 18
