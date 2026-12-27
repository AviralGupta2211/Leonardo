"""Synthetic controls for the single-take IRIS focus check."""

import json
import sys
from pathlib import Path
from unittest.mock import mock_open

import pytest


@pytest.fixture(scope="module")
def lab():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from experiments.iris import focus_check

    return focus_check, np, cv2


def picture(lab, offset=0, *, tip=(1000, 770), roll=0, omit=None, duplicate=False, dot_x=-21):
    """Draw the marks in barrel coordinates, then project into the picture."""
    _, np, cv2 = lab
    image = np.zeros((1080, 1920, 3), dtype=np.uint16)
    enamel = (54000, 54000, 54000)
    copper = (13000, 27000, 57000)
    angle = np.radians(roll)
    u = np.array([np.cos(angle), np.sin(angle)])
    v = np.array([-u[1], u[0]])

    def xy(x, y):
        return np.rint(tip + x * u + y * v).astype(np.int32)

    def bar(x, y, width, height, color=enamel):
        corners = [
            xy(x + i * width / 2, y + j * height / 2)
            for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]
        cv2.fillConvexPoly(image, np.array(corners), color)

    def label(x):
        if omit != "tick":
            bar(x, -100, 8, 72)
        if omit != "one":
            bar(x - 68, -228, 14, 96)
        if omit != "dot":
            cv2.circle(image, xy(x + dot_x, -188), 9, enamel, -1)
        if omit != "five":
            points = [(66, -270), (24, -270), (24, -231), (66, -231), (66, -186), (24, -186)]
            cv2.polylines(image, [np.array([xy(x + a, b) for a, b in points])], False, enamel, 12)

    if omit != "pointer":
        bar(0, 112, 20, 224, copper)
    bar(135, 45, 8, 90)  # Fixed depth mark
    bar(180, 257, 700, 18, copper)  # Trim
    label(offset)
    if duplicate:
        label(offset + 360)
    if abs(offset) > 250:
        bar(0, -100, 8, 72)  # An unrelated graduation already over the pointer
    return image


@pytest.mark.parametrize(
    "offset,tip,roll",
    [(-850, (1000, 1008), 14), (-365, (840, 840), 8), (0, (720, 730), -6), (24, (990, 800), 5)],
)
def test_follow_mark_despite_translation_roll_and_other_ticks(lab, offset, tip, roll):
    subject, _, _ = lab
    row = subject.measure(picture(lab, offset, tip=tip, roll=roll))
    assert abs(row["offset_px"] - offset) <= 2
    if offset == 0:
        assert abs(row["tick_xy_px"][0] - row["axis_x_at_tick_y_px"]) <= 2
        assert abs(row["tick_xy_px"][0] - row["pointer_tip_xy_px"][0]) > 4


@pytest.mark.parametrize("omit", ["pointer", "tick", "one", "dot", "five"])
def test_loss_of_marker(lab, omit):
    subject, _, _ = lab
    with pytest.raises(ValueError, match="pointer" if omit == "pointer" else "graduation"):
        subject.measure(picture(lab, omit=omit))


def test_centered_decimal_is_not_the_1_5_label(lab):
    subject, _, _ = lab
    with pytest.raises(ValueError, match="graduation"):
        subject.measure(picture(lab, dot_x=0))


def test_ambiguity_and_bad_format(lab):
    subject, np, _ = lab
    with pytest.raises(ValueError, match="ambiguous"):
        subject.measure(picture(lab, duplicate=True))
    for image in (picture(lab).astype(np.uint8), picture(lab)[::2, ::2]):
        with pytest.raises(ValueError, match="BGR16"):
            subject.measure(image)


def pull(frame, end=0):
    phase = min(1, max(0, (frame - 71) / 37))
    return round(-850 + (850 + end) * phase**2 * (3 - 2 * phase))


def test_wrong_landing_even_with_unrelated_tick_aligned(lab):
    subject, _, _ = lab
    for wrong in (-365, -9, 10):
        observed = subject.measure(picture(lab, wrong))["offset_px"]
        result = subject.assess({f: pull(f, observed) for f in subject.FRAMES})
        assert result["checks"]["stable"] and not result["checks"]["aligned"]
        assert not result["ok"]


def test_hold_drift_freeze_jump_and_incomplete_series(lab):
    subject, _, _ = lab
    offsets = {f: pull(f) for f in subject.FRAMES}
    assert subject.assess(offsets)["ok"]
    drift = subject.assess({**offsets, 116: -3, 117: 3})
    assert drift["checks"]["aligned"] and not drift["checks"]["stable"]
    assert not subject.assess(dict.fromkeys(offsets, 0))["ok"]
    assert not subject.assess({**offsets, 92: offsets[87]})["ok"]
    assert not subject.assess({**offsets, 67: -700})["ok"]
    offsets.pop(108)
    with pytest.raises(ValueError):
        subject.assess(offsets)


def test_run_numbered_pictures(lab, monkeypatch):
    subject, _, _ = lab
    names = []

    def read(path):
        names.append(path.name)
        return picture(lab, pull(int(path.stem)))

    monkeypatch.setattr(subject, "_read", read)
    report = subject.run(Path("private"))
    assert names == [f"{i:04}.png" for i in range(65, 130)]
    assert report["ok"] is True and report["result"]["travel_px"] == 850
    assert len(report["frames_bgr16_le_sha256"]) == 64
    assert "private" not in json.dumps(report, allow_nan=False)


def test_cli_writes_new_failure_report_without_paths(lab, monkeypatch):
    subject, _, _ = lab

    def read(path):
        if path.name == "0108.png":
            return picture(lab, omit="pointer")
        raise OSError(str(path))

    opened = mock_open()
    monkeypatch.setattr(subject, "_read", read)
    monkeypatch.setattr(sys, "argv", ["focus_check", "private", "out.json"])
    monkeypatch.setattr(Path, "open", opened)
    with pytest.raises(SystemExit, match="failed"):
        subject.main()
    opened.assert_called_once_with("x")
    data = "".join(call.args[0] for call in opened().write.call_args_list)
    report = json.loads(data)
    assert report["ok"] is False and "private" not in data
    assert "pointer" in report["errors"]["108"]
    assert "picture" in report["errors"]["71"]
