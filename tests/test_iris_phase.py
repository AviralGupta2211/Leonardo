"""Synthetic pixel controls for the IRIS grip diagnostic."""

import json
from itertools import pairwise

import pytest


@pytest.fixture(scope="module")
def lab():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from experiments.iris import phase

    return phase, np, cv2


def picture(lab, offset, *, period=24, amplitude=60):
    """Slanted ridges with a fixed phase origin and known horizontal translation."""
    phase, np, _ = lab
    y, x = np.indices((phase.HEIGHT, phase.WIDTH))
    codes = 110 + amplitude * np.cos(2 * np.pi * (x + 0.21 * y - offset) / period)
    image = np.zeros((1080, 1920, 3), np.uint16)
    crop = image[phase.Y : phase.Y + phase.HEIGHT, phase.X : phase.X + phase.WIDTH]
    crop[:] = np.rint(257 * codes[:, :, None])
    return image


@pytest.mark.parametrize("step, period", [(4.5, 24), (15, 24), (-14, 21.7), (0, 18.5)])
def test_wrapped_translation(lab, step, period):
    phase, _, _ = lab
    a, b = (phase.spectrum(picture(lab, x, period=period)) for x in (0, step))
    row = phase.measure(a, b)
    expected = (step + period / 2) % period - period / 2
    assert row["inconclusive"] is None
    assert row["period_px"] == pytest.approx(period, abs=0.16)
    assert row["cycles"] == pytest.approx(expected / period, abs=0.001)
    assert row["dx_px"] == pytest.approx(expected, abs=0.1)
    assert row["coverage"] == 1 and row["coherence"] > 0.99
    assert row["strength_codes"] == pytest.approx(60, abs=0.5)


def test_reverse_sequence_and_accelerate_across_half_period(lab):
    phase, _, _ = lab
    frames = [phase.spectrum(picture(lab, x)) for x in (0, 9, 20, 33, 48)]

    def steps(sequence):
        return [phase.measure(a, b)["dx_px"] for a, b in pairwise(sequence)]

    forward = steps(frames)
    assert forward == pytest.approx([9, 11, -11, -9], abs=0.01)
    assert steps(reversed(frames)) == pytest.approx([-v for v in reversed(forward)])


@pytest.mark.parametrize("amplitude", [0, 1])
def test_weak_or_absent_even_at_one_endpoint(lab, amplitude):
    phase, _, _ = lab
    weak = phase.spectrum(picture(lab, 2, amplitude=amplitude))
    strong = phase.spectrum(picture(lab, 0))
    for a, b in ((weak, weak), (strong, weak), (weak, strong)):
        row = phase.measure(a, b)
        assert row["coverage"] == 0 and row["inconclusive"]
        assert row["dx_px"] is row["cycles"] is row["period_px"] is None


def test_support_disagreement_and_half_period_tie(lab):
    phase, _, _ = lab
    start = phase.spectrum(picture(lab, 0))
    end = picture(lab, 6)
    end[:, phase.X : phase.X + phase.TILE] = 0
    partial = phase.measure(start, phase.spectrum(end))
    assert partial["coverage"] == 0.75
    assert partial["dx_px"] == pytest.approx(6, abs=0.01)

    split = phase.X + phase.WIDTH // 2
    end[:, :split] = picture(lab, -6)[:, :split]
    conflict = phase.measure(start, phase.spectrum(end))
    assert conflict["coherence"] < 0.01 and conflict["dx_px"] is None
    tie = phase.measure(start, phase.spectrum(picture(lab, 12)))
    assert tie["coherence"] > 0.99 and tie["dx_px"] is None
    assert "half" in tie["inconclusive"]


@pytest.mark.parametrize("other_amplitude", [30, 60])
def test_competing_patterns_moving_opposite_ways(lab, other_amplitude):
    phase, _, _ = lab

    def mix(step):
        primary = picture(lab, step, period=24)
        other = picture(lab, -step, period=16, amplitude=other_amplitude)
        return phase.spectrum(primary // 2 + other // 2)

    row = phase.measure(mix(0), mix(5))
    assert row["secondary_ratio"] == pytest.approx(other_amplitude / 60, abs=0.01)
    if other_amplitude == 60:
        assert row["inconclusive"] == "competing patterns" and row["dx_px"] is None
    else:
        assert row["dx_px"] == pytest.approx(5, abs=0.01)


def test_one_broad_glint_per_tile_is_not_a_ridge_peak(lab):
    phase, np, _ = lab
    image = picture(lab, 0, amplitude=0)
    x = np.arange(phase.WIDTH) % phase.TILE - phase.TILE // 2
    glint = 20 + 200 * np.exp(-(x**2) / 30)
    image[:, phase.X : phase.X + phase.WIDTH] = np.rint(257 * glint[:, None])
    frame = phase.spectrum(image)
    row = phase.measure(frame, frame)
    assert row["strength_codes"] > 20 and row["inconclusive"] == "no in-band peak"
    assert row["dx_px"] is None


def test_order_and_exclusive_cli(lab, tmp_path, monkeypatch):
    phase, _, _ = lab
    seen = []
    frame = picture(lab, 0)

    def read(path):
        seen.append(path.name)
        return frame

    monkeypatch.setattr(phase, "_read", read)
    out = tmp_path / "report.json"
    args = [str(tmp_path / "pictures"), str(out)]
    phase.main(args)
    data = out.read_text()
    report = json.loads(data)
    assert seen == [f"{i:04}.png" for i in range(65, 130)]
    assert [r["frame"] for r in report["pairs"]] == list(range(66, 130))
    assert all(abs(r["dx_px"]) < 1e-10 for r in report["pairs"])
    assert str(tmp_path) not in data
    with pytest.raises(FileExistsError):
        phase.main(args)
    assert out.read_text() == data and len(seen) == 65


def test_missing_or_wrong_png_aborts_before_report(lab, tmp_path):
    phase, np, cv2 = lab
    folder = tmp_path / "pictures"
    folder.mkdir()
    report = tmp_path / "report.json"
    image = picture(lab, 0)
    for invalid in (None, image[::2], image.astype(np.uint8), image[:, :, 0]):
        if invalid is not None:
            assert cv2.imwrite(str(folder / "0065.png"), invalid)
            with pytest.raises(ValueError):
                phase.spectrum(invalid)
        with pytest.raises(ValueError):
            phase.main([str(folder), str(report)])
        assert not report.exists()
