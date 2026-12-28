"""Independent length identity and deliberate faults in the AFTER RAIN controls."""

from importlib import import_module

import pytest


@pytest.fixture(scope="module")
def s():
    pytest.importorskip("numpy")
    return import_module("experiments.after_rain.strain")


@pytest.mark.parametrize("side", (-1, 1))
def test_reference_preserves_length_element(s, monkeypatch, side):
    import numpy as np

    monkeypatch.setattr(s.planform, "bow", None)
    x = np.array([1.0, 24.0, 41.0, 60.0])
    y = np.array([1.0, -35.0, -9.0, 25.0])
    step = 1e-4

    def point(t):
        dx, dz = s.exact(t, y, side, 12, -4, 6)
        h = 0.9 * np.sin(0.065 * t) + t / 60 * (0.059 * y - 1.3 + side * 0.01 * y)
        return np.array([t + dx, h + dz, h])

    u, v, slope = (point(x + step) - point(x - step)) / (2 * step)
    np.testing.assert_allclose(np.hypot(u, v), np.hypot(1, slope), rtol=0, atol=2e-9)
    np.testing.assert_array_equal(s.exact(x, y, side, 0, 0, 0), np.zeros((2, len(x))))
    assert s.exact(0, -20, side, 12, -4, 6) == (0, 0)
    with pytest.raises(ValueError, match="no forward"):
        s.exact(x, y, side, 100, 0, 0)


def test_shipped_flight_and_mesh(s):
    report, replay = s.experiment()
    protocol = report["protocol"]
    assert report["pass_1d"], report["checks"]
    assert protocol["frames"] == [1, 240]
    assert protocol["subframes"] == {"first": 171.25, "last": 239.75, "n": 207}
    assert set(protocol["mesh_frames"]) == {"fore.L", "fore.R", "hind.L", "hind.R"}
    assert all(s.flight.RELEASE in ts for ts in protocol["mesh_frames"].values())
    assert len(replay) == 16
    mesh = report["measurements"]["mesh"]
    a, b = s.STEPS
    assert mesh["grid_corrected_strain"]["n"] == 16 * (2 * a * b + a + b)
    assert mesh["corrected_strain"]["n"] == 16 * (4 * a * b + a + b)
    assert mesh["packed_xyz_mm"]["n"] == 16 * (a + 1) * (b + 1)
    for stats in report["measurements"].values():
        assert 0 < stats["tip_error_mm"]["max_abs"] < stats["tip_exact_shift_mm"]["max_abs"]
        assert stats["key_error_mm"]["max_abs"] < 1e-10


@pytest.mark.parametrize(
    "fault, failed",
    [
        ("disabled", "lower_strain"),
        ("translation", "lower_error_mm"),
        ("control", "same_drive"),
        ("key", "keys_agree"),
        ("reference", "exact_chord_below_1e-5"),
        ("frozen", "simple_exceeds_1pct"),
    ],
)
def test_detect_fault(s, monkeypatch, fault, failed):
    points, _, _ = s.membrane.positions(True, 1, s.STEPS)
    xyz, edges = s.sections(points, True, 1)
    bow = s.planform.bow
    if fault == "key":
        weights = s.planform.weights
        monkeypatch.setattr(s.planform, "weights", lambda pose: (*weights(pose)[:-1], 0))
    if fault == "reference":
        monkeypatch.setattr(s, "exact", lambda *a: bow(*a, preserve=False))
    if fault in ("disabled", "control", "translation"):

        def broken(*args, preserve=True):
            if fault == "translation":
                dx, dz = bow(*args, preserve=preserve)
                return (dx + 5 if preserve else dx), dz
            return bow(*args, preserve=fault == "control")

        monkeypatch.setattr(s.planform, "bow", broken)
    pose = s.flight.Stroke(0, 0, 0, 0) if fault == "frozen" else s.flight.shape(186, 1)
    stats = {}
    s.record(stats, "fore.R", [186], xyz, edges, 1, [pose])
    checks = s.checks(stats)
    assert not checks[failed]
    if fault == "translation":
        assert checks["lower_strain"]  # Length alone misses a displaced section.
