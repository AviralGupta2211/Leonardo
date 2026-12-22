"""Synthetic only. No footage, GPU or downloaded fixtures."""

import pytest

from experiments import iv_holdout as study

cv = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")


def test_disjoint_virtual_cameras():
    assert study.KEYS == tuple(range(0, 241, 8))
    assert len(study.TARGETS) == 90
    assert set(study.KEYS).isdisjoint(study.TARGETS)
    assert sorted(study.KEYS + study.TARGETS) == list(range(0, 241, 2))
    assert study.TARGETS == tuple(k + i for k in study.KEYS[:-1] for i in (2, 4, 6))


def test_translated_edge_uses_correct_inverse_warp():
    a = np.zeros((32, 64, 3), np.uint8)
    a[:, 8:24] = 200
    b = np.roll(a, 8, axis=1)
    f = np.zeros((32, 64, 2), np.float32)
    f[:, :, 0] = 8
    for offset in (2, 4, 6):
        candidates = study.predict(a, b, f, -f, study.grid(32, 64), offset / 8)
        np.testing.assert_array_equal(candidates["hold"], a)
        np.testing.assert_array_equal(candidates["flow"], np.roll(a, offset, axis=1))
        assert candidates["linear"][1, 10, 0] == 200 - 25 * offset


def test_static_and_new_light(monkeypatch):
    monkeypatch.setattr(study, "BOXES", {"hand": (0, 0, 128, 128)})
    a = np.zeros((128, 128, 3), np.uint8)
    risk, f, g = study.prepare(a, a)
    assert all(v == 0 for v in risk.values())
    assert f.shape == g.shape == (128, 128, 2)
    risk, _, _ = study.prepare(a, a + 180)
    assert risk["residual_codes"] > study.RULE["residual_codes"]


def test_one_bad_patch_survives_averaging():
    a = np.zeros((720, 1280, 3), np.uint8)
    b = a.copy()
    b[352:384, 416:448, 0] = 150
    bad = study.score(a, b)
    assert bad["contact"]["peak"] == 50
    assert bad["full"]["mae"] == pytest.approx(50 * 32**2 / (720 * 1280))
    assert bad["hand"]["peak"] == bad["ignition"]["peak"] == 0
    good = study.score(a, a)
    rows = [
        {
            "index": i,
            "preserve": False,
            "hold": good,
            "linear": good,
            "flow": bad if i == 126 else good,
        }
        for i in study.TARGETS
    ]
    summary, guard = study.summarize(rows)
    assert summary["flow"]["contact"]["index"] == 126
    assert guard["missed"] == guard["flow_failures"] == 1
    with pytest.raises(ValueError, match="Incomplete"):
        study.summarize(rows[:-1])


def test_wrong_source_rejected_before_output():
    from pathlib import Path

    with pytest.raises(ValueError, match="SHA"):
        study.run(Path(__file__), Path(__file__))
