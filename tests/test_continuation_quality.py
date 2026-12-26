"""CPU-only still comparisons. The optional published replay reads one development pose."""

import json
import os
from pathlib import Path

import pytest
from PIL import Image

from experiments.continuation_quality import compare, references
from experiments.halo_run import digest

SIZE = (1920, 1080)


def png(path, *patches):
    image = Image.new("RGB", SIZE)
    for color, box in patches:
        image.paste(color, box)
    image.save(path)
    return path


def test_recurrence_requires_agreement_and_keeps_clipped_blocks_in_raster_order(tmp_path):
    disputed = [0, 0, 16, 16]
    first = [32, 16, 48, 32]
    last = [1904, 1072, 1920, 1080]
    x = png(tmp_path / "x.png", ("gray", disputed), ("white", last), ("white", first))
    a = png(tmp_path / "a.png")
    b = png(tmp_path / "b.png", ("white", disputed))
    row = compare(x, a, b)
    assert row["blocks"] == 8160
    assert row["failures_xa"] == row["failures_xb"] == row["failures_both"] == 3
    assert row["failures_ab"] == 1 and row["disagreement_xyxy"] == [disputed]
    assert row["recurrent"] == 2 and row["recurrent_xyxy"] == [first, last]
    assert row["worst_recurrent_xyxy"] == first
    assert row["ab"]["min_block_xyxy"] == disputed
    assert row["a"]["worst_tile_xyxy"] == first
    assert row["a"]["gates"] == {
        "max_luma_mae": True,
        "max_rgb_mae": True,
        "max_tile_mae": False,
        "max_temporal_mae": None,
        "min_ssim": True,
        "min_block_ssim": False,
    }
    assert not row["references_qualified"] and not row["speed_credit"]
    assert json.loads(json.dumps(row, allow_nan=False)) == compare(x, a, b)


def test_spatial_agreement_cannot_qualify_motion_or_speed(tmp_path):
    x, a = png(tmp_path / "x.png"), png(tmp_path / "a.png")
    b = png(tmp_path / "b.png", ((1, 1, 1), (0, 0, 1, 1)))
    row = compare(x, a, b)
    assert row["references_qualified"] and row["a"]["spatial_passed"] and row["b"]["spatial_passed"]
    assert row["recurrent"] == 0 and row["recurrent_xyxy"] == []
    assert row["worst_recurrent_xyxy"] is None and row["worst_recurrent_ssim"] is None
    assert row["protocol_passed"] is None and row["speed_credit"] is False
    for key in ("a", "b", "ab"):
        assert row[key]["temporal_mae"] is row[key]["gates"]["max_temporal_mae"] is None


@pytest.mark.parametrize("missing", [["a"], ["b"], ["a", "b"]])
def test_missing_controls_preserve_any_single_comparison_without_inventing_counts(
    tmp_path, missing
):
    x = png(tmp_path / "x.png")
    paths = {k: tmp_path / f"{k}.png" for k in ("a", "b")}
    for name, path in paths.items():
        if name not in missing:
            png(path, ("white", (0, 0, 16, 16)))
    row = compare(x, paths["a"], paths["b"])
    assert row["missing_references"] == missing
    for key in paths:
        assert (row[key] is None) == (key in missing)
        assert row[f"failures_x{key}"] == (None if key in missing else 1)
        assert row[f"mse_x{key}"] == (None if key in missing else 256 / (1920 * 1080))
    for key in ("ab", "failures_ab", "failures_both", "recurrent", "recurrent_xyxy", "signed_mse"):
        assert row[key] is None
    assert not row["references_qualified"] and not row["speed_credit"]
    json.dumps(row, allow_nan=False)


def test_rejects_misaligned_duplicate_and_invalid_inputs(tmp_path):
    x = png(tmp_path / "frame_0001.png")
    a = png(tmp_path / "a.png")
    with pytest.raises(ValueError, match="independent"):
        compare(x, a, a)
    with pytest.raises(ValueError, match="Mismatched frame"):
        compare(x, a, tmp_path / "frame_0048.png")
    small = tmp_path / "small.png"
    Image.new("RGB", (960, 540)).save(small)
    with pytest.raises(ValueError, match="1920"):
        compare(x, a, small)
    with pytest.raises(ValueError, match="1920"):
        compare(small, a, x)


def test_reference_inventory_never_substitutes_low_sample_or_unpublished_frames(tmp_path):
    base = tmp_path / "forge/hero"
    for shot in ("original", "edit"):
        for frame in (1, 48, 96):
            name = f"frame_{frame:04d}.png"
            assert references(tmp_path, shot, frame) == (
                base / f"seed101{shot}" / name,
                base / f"seed211{shot}" / name,
            )
    for shot, frame in (("other", 1), ("edit", True), ("original", 19)):
        with pytest.raises(ValueError):
            references(tmp_path, shot, frame)
    first, _ = references(tmp_path, "original", 1)
    first.parent.mkdir(parents=True)
    png(first)
    with pytest.raises(ValueError, match="Changed Witness"):
        references(tmp_path, "original", 1)


def test_published_priority_development_pose():
    output = os.environ.get("LEONARDO_RETAINED_OUTPUT")
    if not output:
        pytest.skip("Set LEONARDO_RETAINED_OUTPUT to the retained development output tree")
    root = Path(output)
    evidence = Path(__file__).resolve().parents[1] / "evidence/77-priority/priority-6-2.json"
    study = json.loads(evidence.read_bytes())
    original = next(r for r in study["results"]["priority"] if r["shot"] == "original")
    probe = next(p for p in original["probes"] if p["frame"] == 1)
    candidate = root / "fullframe/priority-6-2/beauty/middle-original-priority/frame_0001.png"
    assert digest(candidate) == probe["sha256"]
    row = compare(candidate, *references(root, "original", 1))
    for key in ("a", "b"):
        assert probe[key].items() <= row[key].items()
        assert row[key]["defects"] == ["max_tile_mae", "min_block_ssim"]
    assert row["ab"]["defects"] == ["min_block_ssim"]
    assert len(row["disagreement_xyxy"]) == row["failures_ab"] == probe["failures_ab"]
    assert len(row["recurrent_xyxy"]) == row["recurrent"] == probe["recurrent"]
    for key in ("failures_both", "signed_mse", "worst_recurrent_ssim", "worst_recurrent_xyxy"):
        assert row[key] == probe[key]
    assert not row["references_qualified"] and not row["speed_credit"]
