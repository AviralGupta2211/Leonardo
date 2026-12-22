"""Synthetic checks only. No renderer, media tools or development frames needed."""

import hashlib
import json

import pytest
from PIL import Image

from experiments import mend, mend_record, take_metrics

SIZE = (64, 32)  # Eight whole decision blocks.


def gray(code, size=SIZE):
    return Image.new("RGB", size, (code,) * 3)


def sequence(*codes):
    return [(i, gray(value)) for i, value in enumerate(codes, 1)]


def replay(base, donor, control):
    return mend_record.evaluate(base, donor, control, range(1, len(base) + 1), SIZE)


@pytest.mark.parametrize(
    ("count", "decision", "chosen"),
    [(0, "focus", 0), (1, "focus", 1), (3, "expand", 3), (4, "expand", 4), (5, "overflow", 8)],
)
def test_escalation_and_ties(count, decision, chosen):
    now = gray(100)
    previous = now.copy()
    for i in range(count):
        previous.paste((0, 0, 0), take_metrics._box(i, SIZE))
    plan = mend.plan(now, previous)
    assert plan.spatial == 0 and plan.temporal == count
    assert plan.decision == decision
    assert plan.masks["guarded"].count(255) == chosen
    assert plan.masks["focus"] == bytes([255] * min(count, 1)).ljust(8, b"\0")
    assert plan.masks["expand"] == bytes([255] * min(count, 4)).ljust(8, b"\0")
    assert mend.plan(now).decision == "cold"
    assert mend.plan(now).masks["guarded"] == b"\xff" * 8


def test_spatial_probe_without_motion():
    image = gray(0)
    for x in range(0, 16, 2):
        image.paste((255, 255, 255), (x, 0, x + 1, 16))
    plan = mend.plan(image, image)
    assert plan.temporal == 0 and plan.spatial > 0
    assert plan.alerts[0] == 255


def test_clipped_grid_and_pixel_copy():
    size = (33, 24)
    mask = bytes([255, 0, 255, 0, 255, 255])
    result = mend.composite(gray(0, size), gray(100, size), mask)
    assert mend.area(size, mask) == 17 * 24 == result.histogram()[100]
    assert result.getpixel((16, 15)) == (0, 0, 0)
    assert result.getpixel((16, 16)) == (100, 100, 100)
    with pytest.raises(ValueError, match="binary"):
        mend.composite(gray(0), gray(100), bytes([1] * 8))


def test_full_hd_rectangle_padding_and_bottom_row():
    size = (1920, 1080)
    risk = [0] * (120 * 68)
    for i in range(5):
        risk[i * 24] = i + 1
    risk[-1] = 6
    mask, boxes = mend.rectangle_plan(size, risk)
    assert len(boxes) == 4
    assert boxes[0] == {"copy": [1536, 816, 1920, 1080], "submit": [1504, 784, 1920, 1080]}
    assert boxes[1]["submit"] == [1504, 0, 1920, 304]
    assert not mask[0] and not mask[24] and mask[-1]
    assert mend.area(size, mask) == 384 * (272 * 3 + 264)
    assert mend.area(size, bytes([255]) * len(mask)) == 1920 * 1080
    assert mend.rectangle_plan(size, [0] * len(mask))[1] == []


def test_control_and_donor_changes_never_affect_masks():
    base = sequence(10, 10, 95)
    first = replay(base, sequence(10, 10, 95), sequence(10, 10, 95))
    second = replay(base, sequence(99, 99, 99), sequence(20, 60, 10))
    assert first["unflagged_failures"] == 0 < second["unflagged_failures"]
    for a, b in zip(first["plans"], second["plans"], strict=True):
        assert a["decision"] == b["decision"] and a["crops"] == b["crops"]

    def hashes(result, name):
        rows = result["routes"][name]["quality"]["frame_metrics"]
        return [row["mask_sha256"] for row in rows]

    for name in mend_record.ROUTES:
        assert hashes(first, name) == hashes(second, name)


def test_silent_bias_and_temporal_error_across_fallback():
    data = replay(sequence(0, 0, 255), sequence(100, 100, 100), sequence(100, 100, 100))
    assert data["decisions"] == {"cold": 1, "focus": 1, "overflow": 1}
    assert data["fallback_frames"] == 2
    guarded = data["routes"]["guarded"]
    assert guarded["missed_blocks"] == guarded["residual_blocks"] == 8
    assert guarded["failed_local_frames"] == guarded["frames_with_misses"] == 1
    assert guarded["refreshed_fraction"] == guarded["recall"] == 2 / 3
    assert guarded["precision"] == 1
    assert guarded["quality"]["max_temporal_mae"] == pytest.approx(100 / 255)
    assert guarded["quality"]["frame_metrics"][2]["temporal_mae"] == pytest.approx(100 / 255)
    assert set(guarded["quality"]["defects"]) == {
        "max_rgb_mae",
        "max_luma_mae",
        "max_tile_mae",
        "min_ssim",
        "min_block_ssim",
        "max_temporal_mae",
    }
    assert data["routes"]["full_fresh"]["quality"]["passed"]
    assert data["routes"]["candidate"]["refreshed_fraction"] == 0
    json.dumps(data, allow_nan=False)


def test_correction_captures_a_local_failure_and_charges_donor_errors():
    before = gray(100)
    before.paste((0, 0, 0), (0, 0, 16, 16))
    candidate = [(1, before), (2, gray(100))]
    control = [(1, before), (2, before)]
    trial = replay(candidate, control, control)["routes"]["focus"]
    assert trial["quality"]["frame_metrics"][1]["captured_blocks"] == 1
    assert trial["quality"]["passed"]
    assert trial["random_expected_hits"] == 1 / 8
    wrong = replay(candidate, sequence(0, 0), control)["routes"]["guarded"]
    assert wrong["missed_blocks"] == 0 < wrong["residual_blocks"]
    assert not wrong["quality"]["passed"]


def test_strict_timeline_and_geometry():
    seq = sequence(0, 0)
    for invalid in (seq[:1], seq[::-1], sequence(0, 0, 0), [(1, gray(0, (16, 16))), seq[1]]):
        with pytest.raises(ValueError):
            replay(seq, invalid, seq)


def test_pinned_roles_and_no_rebinding(monkeypatch):
    for route in mend_record.CANDIDATES:
        shots = mend_record.bindings(route)
        for layout, sources in shots.items():
            assert [r["route"] for r in sources] == [route, "cycles8", "direct3"]
            assert all(r["shot"] == layout for r in sources)
            assert len({r["movie"] for r in sources}) == 3
    with pytest.raises(ValueError, match="candidate"):
        mend_record.bindings("cycles8")
    monkeypatch.setattr(mend_record, "DIRECT_SHA", "0" * 64)
    with pytest.raises(ValueError, match="Changed Direct"):
        mend_record.bindings("rapid")


def test_reject_changed_archive_or_rgb_before_scoring(monkeypatch, tmp_path):
    movie = tmp_path / "movie.mp4"
    movie.write_bytes(b"original")
    row = {"movie": hashlib.sha256(b"original").hexdigest()}
    request = {"writes": [{"frame": 1, "rgb_sha256": "0" * 64}]}
    monkeypatch.setattr(mend_record, "archive", lambda *_: (tmp_path, request))
    monkeypatch.setattr(mend_record.window_record, "rgb_frames", lambda *_: [b"changed"])
    with pytest.raises(ValueError, match="Changed decoded"):
        list(mend_record.frames(tmp_path, row))
    movie.write_bytes(b"new")
    with pytest.raises(ValueError, match="Changed input"):
        list(mend_record.frames(tmp_path, row))


def test_report_checks_reverse_direct_extrema_and_keeps_failures(monkeypatch, tmp_path):
    # Exercise the report path with tiny arrays and a nonidentical, passing donor.
    sources = mend_record.bindings("rapid")
    images = {
        "rapid": sequence(0, 0, 255),
        "cycles8": sequence(99, 99, 100),
        "direct3": sequence(100, 100, 100),
    }
    reverse = replay(images["rapid"], images["direct3"], images["cycles8"])
    for rows in sources.values():
        rows[2]["quality"] = reverse["routes"]["full_fresh"]["quality"]
    monkeypatch.setattr(mend_record, "bindings", lambda _: sources)
    monkeypatch.setattr(mend_record, "frames", lambda root, row: images[row["route"]])
    evaluate = mend_record.evaluate
    monkeypatch.setattr(mend_record, "evaluate", lambda *seq: evaluate(*seq, [1, 2, 3], SIZE))
    path = tmp_path / "result.json"
    args = [str(tmp_path), str(path), "--candidate", "rapid"]
    mend_record.main(args)
    report = json.loads(path.read_text())
    assert not report["live_acceleration_measured"] and not report["delivery_qualified"]
    assert report["held_out_layout"] == "edit"
    for shot in ("original", "edit"):
        data = report["shots"][shot]
        assert data["sources"]["reference"]["route"] == "direct3"
        assert data["routes"]["full_fresh"]["quality"]["passed"]
        assert not data["routes"]["guarded"]["quality"]["passed"]
        assert data["timing"]["offline_total"]["wall_s"] >= data["timing"]["plan"]["wall_s"]
    with pytest.raises(SystemExit):
        mend_record.main(args)
    sources["edit"][2]["quality"]["max_rgb_mae"] = 1.0
    with pytest.raises(ValueError, match="max_rgb_mae"):
        mend_record.shot_study(tmp_path, sources["edit"])
