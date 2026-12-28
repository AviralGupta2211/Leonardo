"""The shutter trial fails closed when the index disappears or the control lacks detail."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from experiments.iris import shutter_check as probe


def test_two_known_contrast_bands():
    x = np.arange(1920) * 2 * np.pi
    row = 128 + 10 * np.cos(x / 64) + 23 * np.sin(x / 19.2)
    picture = np.broadcast_to(
        np.rint(row * 257).astype("<u2")[None, :, None], (1080, 1920, 3)
    ).copy()
    values = probe.bands(picture)
    assert values == pytest.approx({"fine": 23, "broad": 10}, abs=0.05)


def test_smaller_stripes_alone_cannot_qualify():
    control = [{"index": -16, "fine": 32.0, "broad": 20.0} for _ in probe.PILOT]
    trial = [{"index": -15, "fine": 16.0, "broad": 16.0} for _ in probe.PILOT]
    assert probe.score(control, trial)["met_target"]
    trial[1]["index"] = None
    assert not probe.score(control, trial)["met_target"]
    trial[1]["index"] = -15
    for row in trial:
        row["broad"] = 14.9
    assert not probe.score(control, trial)["met_target"]
    for row in trial:
        row.update(fine=20.0, broad=20.0)
    assert not probe.score(control, trial)["met_target"]
    with pytest.raises(ValueError, match="incomplete"):
        probe.score(control[:-1], trial)
    control[2]["fine"] = 0
    with pytest.raises(ValueError, match="weak reference"):
        probe.score(control, trial)
