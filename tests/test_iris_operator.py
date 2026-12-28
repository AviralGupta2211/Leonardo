"""Image-domain checks on known translations plus sound boundaries."""

import wave

import pytest


@pytest.fixture(scope="module")
def lab():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from experiments.iris import operator_check

    return operator_check, np, cv2


def test_tracked_direction_and_controls(lab):
    op, np, cv2 = lab
    base = np.random.default_rng(45).integers(0, 255, (256, 384), dtype="uint8")
    base = cv2.GaussianBlur(base, (5, 5), 0)
    t = np.arange(72) * np.pi / 36
    expected = np.column_stack((2.2 * np.sin(t), 0.85 * np.cos(2 * t)))
    rows = []
    for x, y in expected:
        warp = np.array([[1, 0, x], [0, 1, y]])
        rows.append(op.track(base, cv2.warpAffine(base, warp, (384, 256))))
    summary = op.summarize(expected, rows)
    assert summary["ok"] and summary["motion"]["rms_px"] < 0.05
    assert not summary["no_motion"]["ok"] and not summary["wrong_sign"]["ok"]
    rows[15]["count"] = 23
    assert not op.summarize(expected, rows)["ok"]
    with pytest.raises(ValueError):
        op.track(np.zeros_like(base), base)


def test_metric_rejects_wrong_shape_or_stale_motion(lab):
    op, np, _ = lab
    blank = np.zeros((72, 2))
    for invalid in (blank[:-1], np.full_like(blank, np.nan)):
        with pytest.raises(ValueError):
            op.score(blank, invalid)
    outliers = blank.copy()
    outliers[17:23, 1] = 1
    row = op.score(blank, outliers)
    assert not row["ok"] and row["rms_px"] < 0.35 and row["p95_px"] > 0.55
    assert row["worst_frame"] == 78


def test_exact_stereo_in_and_out(lab, tmp_path):
    op, np, _ = lab
    source = tmp_path / "Long.wav"
    pcm = np.arange(2 * 720000).reshape(-1, 2).astype("<i2")
    with wave.open(str(source), "wb") as out:
        out.setparams((2, 2, 48000, len(pcm), "NONE", "none"))
        out.writeframes(pcm.tobytes())
    dest = tmp_path / "Shot.wav"
    op.clip(source, dest)
    with wave.open(str(dest), "rb") as clip:
        assert clip.getparams()[:4] == (2, 2, 48000, 144000)
        assert clip.readframes(144001) == pcm[120000:264000].tobytes()
    with pytest.raises(FileExistsError):
        op.clip(source, dest)
