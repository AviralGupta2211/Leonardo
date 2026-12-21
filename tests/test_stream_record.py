"""Bind clocks to the exact route, results, archive and GPU records."""

import pytest

from experiments import stream_record as study


def test_no_clock_substitution(tmp_path):
    costs = {}
    for label in ("archive", "stream", "png"):
        folder = tmp_path / label
        folder.mkdir()
        filename = "receipt.json" if label == "archive" else "result.json"
        (folder / filename).write_text(label)
        if label != "archive":
            costs[label] = {
                **study.binding("original", tmp_path, label),
                "wall_s": 2,
                "cpu_s": 1,
                "max_child_rss_native_lifetime": 20,
                "max_self_rss_native_lifetime": 10,
            }
    study.check_clock(costs, "original", tmp_path)
    with pytest.raises(ValueError, match="shot"):
        study.check_clock(costs, "edit", tmp_path)
    (tmp_path / "stream/result.json").write_text("other")
    with pytest.raises(ValueError, match="result_sha256"):
        study.check_clock(costs, "original", tmp_path)
    (tmp_path / "stream/result.json").write_text("stream")
    (tmp_path / "archive/receipt.json").write_text("other")
    with pytest.raises(ValueError, match="archive_sha256"):
        study.check_clock(costs, "original", tmp_path)


@pytest.mark.parametrize("bad", ["width", "fps", "crf", "wall", "probe"])
def test_archive_contradictions(bad):
    timings = {
        "encode": {"wall_s": 1},
        "decode": {"wall_s": 1},
        "probe": {"wall_s": 1},
        "png_verify_decode_and_raw_write_s": 1,
        "png_and_rgb24_sha256_s": 1,
        "verification_s": 1,
        "wall_s": 7,
    }
    record = {
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "frames": study.FRAMES,
        "timings": timings,
        "encoder": {"codec": "libx264rgb", "crf": 0, "preset": "ultrafast", "input": "rgb24"},
    }
    study.check_archive(record)
    if bad == "crf":
        record["encoder"]["crf"] = 25
    elif bad == "wall":
        timings["wall_s"] = 0
    elif bad == "probe":
        timings["probe"]["wall_s"] = 20
    else:
        record[bad] = 1
    with pytest.raises(ValueError):
        study.check_archive(record)


def test_saved_worker_device():
    row = {
        "index": 1,
        "wall_s": 1,
        "setup_s": 0.1,
        "gpu_s": 0.6,
        "pose_s": 0.05,
        "device": "GPU",
    }
    receipt = {
        "setup_s": 0.05,
        "wall_s": 2,
        "worker": {"wall_s": 1.5},
        "device": "GPU",
        "frames": [1],
        "writes": [{"worker": row, "filter_s": 0.0, "display_png_s": 0.1}],
    }
    study.relay_record.check_times(receipt)
    row["device"] = "unrelated"
    with pytest.raises(ValueError, match="device"):
        study.relay_record.check_times(receipt)
