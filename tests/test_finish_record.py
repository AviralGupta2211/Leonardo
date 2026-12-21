import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from experiments.finish_record import matrix, validate_times
from experiments.finish_run import Display
from experiments.lathe_record import SUBJECTS


def test_arms_match():
    counts = 0
    for _, edited in SUBJECTS.values():
        arms, pairs = matrix(edited)
        counts += sum(96 if item.arm.selected == "full" else 3 for item in arms.values())
        for a, b in pairs:
            assert arms[a].arm.height == arms[b].arm.height
            assert arms[a].arm.selected == arms[b].arm.selected
        assert arms["movie"].arm.samples == 8 and arms["movie"].method == "color"
        assert ("conventional" in arms) == (not edited)
        assert arms["movie"].arm.selected == "full"
        if not edited:
            assert arms["conventional"].arm.threshold == 0.05
            assert arms["conventional"].arm.samples == 8
            assert arms["hdguided"].arm.mode == 4 and arms["hdhybrid"].arm.mode == 6
    assert counts == 720


def test_overlapping_components_do_not_mask_invalid_totals():
    w = {"wall_s": 0.78, "gpu_s": 0.71}
    row = {"filter_s": 0.7, "display_s": 0.02, "png_s": 0.1, "worker": w}
    timing = {
        "writes": [row],
        "filter": "color",
        "filter_setup_s": 0.01,
        "prepare_s": 0.04,
        "wall_s": 1.16,
        "worker": {"wall_s": 1.0},
        "filter_s": 0.7,
        "display_s": 0.02,
        "png_s": 0.1,
        "gpu_s": 0.71,
    }
    with pytest.raises(ValueError, match="pipeline"):
        validate_times(timing)
    timing.update(wall_s=1.92, worker={"wall_s": 1.73})
    validate_times(timing)
    for overrides in (
        {"filter_s": 0.8},
        {"gpu_s": 1.4},
        {"worker": {"wall_s": 0.75}},
        {"writes": [{**row, "filter_s": -1}], "filter_s": -1},
        {"filter_setup_s": float("inf")},
        {"wall_s": 0.9},
        {"writes": [{**row, "worker": {**w, "wall_s": 2.1}}]},
    ):
        with pytest.raises(ValueError):
            validate_times({**timing, **overrides})


def test_two_stage_pipeline_and_archive_costs():
    from experiments.finish_record import check_archive_cost

    row = {
        "filter_s": 0.25,
        "display_s": 0.025,
        "png_s": 0.025,
        "worker": {"wall_s": 0.3, "gpu_s": 0.2},
    }
    r = {
        "writes": [row] * 3,
        "filter": "color",
        "filter_setup_s": 0.01,
        "prepare_s": 0.01,
        "worker": {"wall_s": 1.0},
        "wall_s": 1.4,
    }
    for k in ("filter_s", "display_s", "png_s", "gpu_s"):
        r[k] = sum(v.get(k, v["worker"].get(k)) for v in r["writes"])
    with pytest.raises(ValueError, match="pipeline"):
        validate_times(r)
    validate_times({**r, "worker": {"wall_s": 1.25}})
    t = {
        "wall_s": 6.05,
        "png_verify_decode_and_raw_write_s": 1.88,
        "png_and_rgb24_sha256_s": 0.30,
        "encode": {"wall_s": 0.40},
        "probe": {"wall_s": 2.55},
        "decode": {"wall_s": 0.44},
        "verification_s": 0.47,
    }
    check_archive_cost(t)
    with pytest.raises(ValueError):
        check_archive_cost({**t, "wall_s": 0.01})


@pytest.mark.skipif(shutil.which("c++") is None, reason="needs c++")
def test_display_interpolation_and_buffer_checks(tmp_path):
    lib = tmp_path / "display.so"
    src = Path(__file__).parents[1] / "experiments" / "finish_display.cpp"
    subprocess.run(
        ["c++", "-std=c++17", "-fPIC", "-shared", "-pthread", str(src), "-o", str(lib)], check=True
    )
    lut = tmp_path / "table.png"
    table = Image.new("RGB", (65 * 65, 65))
    table.putpixel((0, 0), (8, 2, 3))
    table.putpixel((1, 0), (16, 4, 5))
    table.putpixel((65**2 - 1, 64), (255, 250, 245))
    table.save(lut)
    display = Display(lib, lut, 2, 1)
    data = struct.pack("6f", (2**0.125 - 1) / 512, 0, -1, 200, 200, 200)
    assert display(data).tobytes() == bytes([12, 3, 4, 255, 250, 245])
    for bad in (data[1:], data + data, struct.pack("6f", float("nan"), 1, 1, 0, 0, 0)):
        with pytest.raises(ValueError):
            display(bad)
