"""Component timing may be reported only for complete passing controls."""

import pytest

from experiments.cards_study import Study, fold, metric, relative


def test_no_ratio_for_noisy_or_incomplete_references():
    ok = {"passed": True, "protocol_passed": True, "temporal_pairs": 95}
    controls = [{"process_wall_s": v} for v in [12, 10]]
    series = {"wall_s_with_hashes": 2, "scene_to_last_png_s": 1.6}
    assert relative(controls, series, [ok] * 3) == 5
    for i in range(3):
        for field, value in [("passed", False), ("protocol_passed", False), ("temporal_pairs", 94)]:
            checks = [ok] * 3
            checks[i] = {**ok, field: value}
            assert relative(controls, series, checks) is None
    with pytest.raises(ValueError):
        relative(controls, series, [ok] * 2)


def test_ordered_digest():
    a, b = "00" * 32, "ab" * 32
    assert fold([a, b]) != fold([b, a])


def test_sparse_receipt_requires_matching_frame_hashes():
    refs = ["01" * 32, "02" * 32, "03" * 32]
    alt = ["04" * 32] * 3
    row = {
        "frame_numbers": [1, 48, 96],
        "size": [640, 360],
        "temporal_pairs": 0,
        "scoring": "unscored_sparse",
        "frame_metrics": [
            {"frame": i, "min_block_ssim": 0.9, "diagnostic": {"edge_error_fraction": 0.0}}
            for i in [1, 48, 96]
        ],
        "png_sha256": {"reference": refs, "candidate": alt},
    }
    assert metric(row, refs, alt, 360, False)["low_structure_frames"] == [1, 48, 96]
    with pytest.raises(ValueError):
        metric(row, refs[::-1], alt, 360, False)
    with pytest.raises(ValueError):
        metric(row, refs, alt, 360, True)


def test_incomplete_study_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        Study(tmp_path).collect()
