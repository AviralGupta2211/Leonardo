"""Recompute all 73,440 scheduled luma block scores without Blender."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from experiments.lathe_record import read
from experiments.reference_grid import replay, schedule

ROOT = Path(__file__).resolve().parents[1] / "evidence/173-reference-pair"
PANEL = ROOT / "panel.json"
GRIDS = ROOT / "grids"


def test_frozen_capture():
    assert sha256(PANEL.read_bytes()).hexdigest() == (
        "d27932e62bc9fca74c7378c04b00783f652724a153d9b95b7a37c6217f7c3b5e"
    )
    index = "".join(
        f"{sha256(p.read_bytes()).hexdigest()}  grids/{p.name}\n"
        for p in sorted(GRIDS.glob("*.json"))
    )
    assert sha256(index.encode()).hexdigest() == (
        "a929241f8c26fd3252560a9dc12a3510ad45a5a6686fe5de20cd89832f9a4e49"
    )


def test_schedule_and_independent_covariance():
    report = read(PANEL)
    assert report["protocol_passed"] is None
    assert not report["references_frozen"] and not report["speed_credit"]
    assert report["required_4096"] == {"original": [1, 48], "edit": [96]}
    assert not report["primary"]["spatial_passed"]
    assert report["escalation"]["spatial_passed"]
    assert report["escalation"]["changes"]["2048_to_4096"]["cross_all"] == 1
    assert report["primary"]["changes"]["256_to_2048"]["cross_all"] == 28
    assert len(report["runs"]) == 16
    assert sum(len(r["writes"]) for r in report["runs"]) == 34
    failed = {}
    files = set()
    for name, key, hashes, pair in schedule(report):
        files.add(name)
        scores = replay(read(GRIDS / name), hashes, pair)
        assert len(scores) == 8160
        if min(scores) < 0.92:
            failed[key] = [i for i, s in enumerate(scores) if s < 0.92]
    assert len(files) == 9
    assert {p.name for p in GRIDS.iterdir()} == files
    assert failed == {
        (2048, "original", 1): [5599],
        (2048, "original", 48): [2784],
        (2048, "edit", 96): [4244, 4364],
    }


def test_mismatched_images_missing_pose_and_wrong_statistics():
    panel = read(PANEL)
    name, _, hashes, pair = next(schedule(panel))
    doc = read(GRIDS / name)
    with pytest.raises(ValueError, match="inputs"):
        replay(doc, hashes[::-1], pair)
    with pytest.raises(ValueError, match="integer"):
        replay(doc, hashes, {**pair, "disagreement_indices": []})
    doc["moments"][-1][0] = 256
    with pytest.raises(ValueError, match="grid"):
        replay(doc, hashes, pair)
    for change in ("add", "drop"):
        copy = deepcopy(panel)
        poses = copy["escalation"]["poses"]
        if change == "drop":
            poses.pop()
        else:
            poses.append(poses[0])
        with pytest.raises(ValueError, match="view"):
            list(schedule(copy))


def test_removed_followup_and_false_spatial_pass():
    panel = read(PANEL)
    with pytest.raises(ValueError, match="panel"):
        list(schedule({**panel, "escalation": None}))
    trimmed = deepcopy(panel)
    trimmed["required_4096"].pop("edit")
    follow = trimmed["escalation"]
    follow["frames_by_shot"].pop("edit")
    follow["poses"] = [p for p in follow["poses"] if p["shot"] != "edit"]
    with pytest.raises(ValueError, match="selection"):
        list(schedule(trimmed))
    name, _, hashes, pair = next(schedule(panel))
    doc = read(GRIDS / name)
    with pytest.raises(ValueError, match="integer"):
        replay(doc, hashes, {**pair, "min_block_xyxy": [0, 0, 16, 16]})
    pair["gates"]["min_block_ssim"] = True
    pair["spatial_passed"] = True
    with pytest.raises(ValueError, match="gate"):
        list(schedule(panel))
    with pytest.raises(ValueError, match="gate"):
        replay(doc, hashes, pair)


def test_control_ranges_and_removed_panel_receipts():
    panel = read(PANEL)
    doc = {**panel, "escalation_requested": False, "escalation": None}
    with pytest.raises(ValueError, match="receipts"):
        list(schedule(doc))
    doc["runs"] = [r for r in panel["runs"] if r["samples"] != 4096]
    assert len(list(schedule(doc))) == 6
    pair = doc["primary"]["poses"][0]["within"]["2048"]
    for k, value in (
        ("rgb_mae", -0.1),
        ("luma_mae", 1.01),
        ("ssim", -1.1),
        ("min_block_ssim", 1.01),
    ):
        old = pair[k]
        pair[k] = value
        with pytest.raises(ValueError, match="range"):
            list(schedule(doc))
        pair[k] = old
