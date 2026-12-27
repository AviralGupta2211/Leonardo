"""Test the image detector separately from the shot and the clock decision."""

import pytest


@pytest.fixture(scope="module")
def lab():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from experiments.iris import pupil

    return pupil, np, cv2


@pytest.mark.parametrize("radius", [181, 272, 446, 493])
def test_circle_behind_glint(lab, radius):
    subject, np, cv2 = lab
    bgr = np.full((1080, 1920, 3), 16000, np.uint16)
    cv2.circle(bgr, (959, 540), radius, (2500, 1500, 2200), -1)
    cv2.line(bgr, (940, 520), (1190, 1), (65535, 55000, 14000), 96)
    bgr[400:650, 960:] = 0
    row = subject.measure(bgr)
    assert 180 <= row["rays"] < 360
    assert abs(row["radius_px"] - radius) < 5


def test_missing_picture_or_boundary(lab):
    subject, np, _ = lab
    for image in (
        np.zeros((1080, 1920, 3), np.uint16),
        np.zeros((1080, 1920, 3), np.uint8),
        np.zeros((719, 1280, 3), np.uint16),
    ):
        with pytest.raises(ValueError):
            subject.measure(image)


def test_detect_even_one_frame_either_way(lab):
    subject, _, _ = lab
    values = {f: round(subject.projected(f, 0) * 0.99) for f in range(139, 196)}
    assert subject.assess(values)["ok"]
    controls = subject.controls(values)
    assert all(not c["ok"] for c in controls.values())
    for label, shift in (("early", -1), ("late", 1)):
        for name in ("open", "close"):
            assert controls[label]["events"][name]["lag"] == shift
    wrong_size = subject.assess({f: v * 1.1 for f, v in values.items()})
    assert not wrong_size["ok"]
    assert all(event["ok"] for event in wrong_size["events"].values())
    delayed = {f: subject.projected(f, 1 if f >= 177 else 0) for f in values}
    result = subject.assess(delayed)
    assert not result["ok"] and result["events"]["close"]["ok"]
    assert result["events"]["open"]["lag"] == 1


def test_require_every_measurement(lab):
    subject, _, _ = lab
    y = dict.fromkeys(range(139, 196), 200)
    assert not subject.assess(y)["ok"]
    for v in (0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            subject.assess({**y, 177: v})
    y.pop(150)
    with pytest.raises(ValueError):
        subject.assess(y)
