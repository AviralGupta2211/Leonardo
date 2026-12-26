"""Check the public precision archive using only Python and the checkout."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT / "evidence/170-reconstruction"
REPORT = ROOT / "evidence/182-precision/precision.json"
ARCHIVED = "e996413e526e875573d0476fc53148b1dca8b36a2ec25ced9d7133bf4b58cae5"
DIAGNOSTIC = "d5cb55d9e150ffee1b1fc7ef89ac3125d303073228600270f901b1aa90f62c3b"
CONTROL = "985c593763412191264b4bb6c02786ce978d0ebd5b055209fc4e071f38fb2714"
BUILD = "06d897211c7e3995d6aecfe634f41cd7300caa82eec4ea5b4b831f8af60e3397"


def test_exact_archive_sources_and_capture_identity():
    raw = REPORT.read_bytes()
    assert len(raw) == 11_359 and sha256(raw).hexdigest() == ARCHIVED
    report = json.loads(raw)
    assert report["schema"] == "recon-iv-precision/1" and report["speed_credit"] is False
    names = (
        "recon_iv_precision.py",
        "recon_iv_control.py",
        "recon_iv_filter.py",
        "recon_iv_filter.metal",
    )
    assert report["source_sha256"]["recon_iv_precision.py"] == DIAGNOSTIC
    assert report["source_sha256"] == {
        name: sha256((ROOT / "experiments" / name).read_bytes()).hexdigest() for name in names
    }
    source = (PRIOR / "controlled.json").read_bytes()
    assert sha256(source).hexdigest() == report["control_sha256"] == CONTROL
    assert sha256((PRIOR / "build.json").read_bytes()).hexdigest() == BUILD
    control = json.loads(source)
    assert (
        report["trace"]
        == control["trace"]
        == {"build": BUILD, "profile": 2, "mode": 2, "samples": 4, "seed": 37}
    )
    assert report["receipt_sha256"] == control["receipt_sha256"]
    assert len(set(report["receipt_sha256"].values())) == 14
    assert (control["frames"], control["arrays"]) == (28, 80)
    assert report["scaled_error"] == control["scaled_error"] == "abs(device-oracle)/(1+abs(oracle))"
    for stage, eps in (("reduce", 4), ("resolve", 64)):
        sparse = control["oracle"][stage]
        assert sparse["scaled_tolerance"] == report["scaled_tolerance"][stage] == eps * 2**-23
        assert sparse["channels"] == 26_928 and sparse["max_scaled"] <= sparse["scaled_tolerance"]


def test_full_panel_counts_extrema_and_support():
    report = json.loads(REPORT.read_bytes())
    poses = report["poses"]
    control = json.loads((PRIOR / "controlled.json").read_bytes())
    counts = Counter()
    for pose, source in zip(poses, control["poses"], strict=True):
        assert all(pose[key] == source[key] for key in ("scene", "name", "frame", "size"))
        w, h = pose["size"]
        assert pose["support"]["pixels"] == w * h
        counts.update(pose["support"])
        for stage, row in pose["comparisons"].items():
            assert row["pixels"] == (w * h // 4 if stage == "reduce" else w * h)
            assert row["channels"] == 3 * w * h
            limit = report["scaled_tolerance"]["reduce" if stage == "reduce" else "resolve"]
            assert (row["max_scaled"] > limit) == (row["above_channels"] > 0)
    assert dict(counts) == report["support"]
    assert counts["pixels"] == 4_608_000
    assert counts["rounded_crossings"] == counts["float32_crossings"] == 2_548
    assert counts["rounded_vs_float32_disagreements"] == counts["above_outside_crossings"] == 0
    assert counts["changed_pixels"] == 7 and counts["rounded_input_changed_pixels"] == 9
    assert counts["smoothstep_changes"] == counts["rounded_input_vs_boundary_pixels"] == 2
    assert counts["cleared_channels"] == 14
    assert counts["introduced_channels"] == counts["residual_channels"] == 0

    assert set(report["summary"]) == {"reduce", "linear", "guided", "detail", "detail_boundary"}
    for stage, summary in report["summary"].items():
        rows = [pose["comparisons"][stage] for pose in poses]
        for key in ("channels", "pixels", "above_channels", "above_pixels"):
            assert summary[key] == sum(row[key] for row in rows)
        for key in ("max_abs", "max_scaled"):
            assert summary[key] == max(row[key] for row in rows)
        assert summary["channels"] == 13_824_000
        expected = (6, 14) if stage == "detail" else (0, 0)
        assert (summary["above_pixels"], summary["above_channels"]) == expected


def test_all_exceedances_round_to_a_quarter_outside_the_sparse_grid():
    report = json.loads(REPORT.read_bytes())
    grids = json.loads((PRIOR / "controlled.json").read_bytes())["low_grid_cartesian_xy"]
    limit = report["scaled_tolerance"]["resolve"]
    locations = []
    for pose in report["poses"]:
        w, h = pose["size"]
        grid = grids[f"{w}x{h}"]
        detail = pose["comparisons"]["detail"]
        cases = pose["detail_examples"]
        assert len(cases) == detail["above_pixels"]
        assert sum(len(c["above_before"]) for c in cases) == detail["above_channels"]
        for case in cases:
            x, y = case["xy"]
            assert 0 <= x < w and 0 <= y < h and case["on_sparse_grid"] is False
            assert x // 2 not in grid["x"] or y // 2 not in grid["y"]
            m = case["mass_binary64"]
            assert m < 0.25 == unpack("<f", pack("<f", m))[0]
            assert case["mass_rounded"] == case["mass_float32"] == 0.25
            assert case["before"]["max_scaled"] > limit >= case["after"]["max_scaled"]
            assert not case["above_after"]
            locations.append((pose["frame"], x, y, case["above_before"]))
    assert locations == [
        (48, 591, 282, [0, 1, 2]),
        (58, 363, 182, [0, 1, 2]),
        (58, 208, 557, [2]),
        (58, 373, 605, [2]),
        (58, 1541, 923, [0, 1, 2]),
        (69, 1496, 573, [0, 1, 2]),
    ]
