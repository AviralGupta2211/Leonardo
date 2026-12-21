import json

import pytest

from experiments import dial_patch, dial_union


def rows(bad):
    return [{"frame": i, "min_block_ssim": 0.919 if i in bad else 0.92} for i in range(1, 97)]


def first(a=(), b=(), c=()):
    return {
        "unchanged": {
            "comparisons": {
                "s37_vs_s193": {"frame_metrics": rows(a)},
                "s811_vs_s37": {"frame_metrics": rows(b)},
                "s811_vs_s193": {"frame_metrics": rows(c)},
            }
        },
        "target_frames": dial_patch.choose(rows(a))[1],
    }


def test_policy_boundary_merge_and_guard():
    assert dial_patch.choose(rows([1, 2, 96])) == ([1, 2, 96], [1, 2, 3, 95, 96])
    assert dial_patch.choose(rows([])) == ([], [])
    assert dial_patch.choose(rows([95, 96]))[1] == [94, 95, 96]


def test_union_keeps_control_out_and_only_reuses_identical_seed():
    r = first([20], [37], [37, 88])
    selected = dial_union.select(r)
    assert selected["frames"] == [19, 20, 21, 36, 37, 38, 87, 88, 89]
    assert selected["new_frames"]["s193"] == selected["new_frames"]["s37"] == selected["frames"][3:]
    for key in ("s811", "s1229"):
        assert selected["new_frames"][key] == selected["frames"]
    r["unchanged"]["comparisons"]["s1229_vs_s193"] = {"frame_metrics": rows([9])}
    with pytest.raises(ValueError):
        dial_union.select(r)


def test_first_pair_can_pass_before_control_exposes_a_new_frame(tmp_path, monkeypatch):
    report = first([], [37])
    report["project_sha256"] = "source"
    selected = dial_union.select(report)
    assert selected["reused"] == []
    calls = []

    def read(folder, seed, frames, *args, **kwargs):
        calls.append(folder.parent.name)
        return {
            "process_wall_s": 1,
            "frame_sha256": {
                f"frame_{f:04d}.png": f"{folder.parent.name}-{seed}-{f}" for f in frames
            },
        }

    monkeypatch.setattr(dial_union.verify, "score", lambda *a: report)
    monkeypatch.setattr(dial_union.verify, "_read", lambda p: selected)
    monkeypatch.setattr(dial_union.verify, "_verify", read)
    monkeypatch.setattr(dial_union, "comparisons", lambda *a: {})
    results = dial_union.audit(tmp_path, tmp_path / "project")
    assert results["total_render_s_including_round_one"] == 8
    assert "patch" not in calls
    assert calls.count("union") == 4


@pytest.mark.parametrize("broken", [None, False, -2, 8, float("nan")])
def test_reject_unmeasured_fields(broken):
    metrics = rows([1])
    metrics[-1]["min_block_ssim"] = broken
    with pytest.raises(ValueError):
        dial_patch.choose(metrics)
    with pytest.raises(ValueError):
        dial_patch.choose(list(reversed(metrics)))


def test_inconsistent_and_excessive_targets():
    r = first([1])
    r["target_frames"].append(50)
    for wrong in (r, first(), first(range(30))):
        with pytest.raises(ValueError):
            dial_union.select(wrong)


def test_refit_uses_unsolved_positions_only():
    arm = {"pairs": {"a": {"failed_frames": [90]}, "b": {"failed_frames": [1, 90]}}}
    assert dial_union.next_frames(arm, [1, 89]) == [2, 90, 91]


def test_final_diagnostic_not_a_fresh_holdout():
    from pathlib import Path

    d = Path(__file__).parents[1] / "evidence/29-repair"
    b = json.loads((d / "union.json").read_text())
    r = json.loads((d / "refit.json").read_text())
    assert r["before"]["ordered_sha256"] == b["arms"]["same_policy"]["ordered_sha256"]
    assert r["before"]["pairs"] == b["arms"]["same_policy"]["pairs"]
    assert r["additional_frames"] == dial_union.next_frames(r["before"], b["selection"]["frames"])
    assert set(r["additional_receipts"]) == {f"refit/s{s}" for s in dial_union.SEEDS}
    assert sum(x["frame_count"] for x in r["additional_receipts"].values()) == 8
    assert r["total_render_s"] == pytest.approx(
        b["total_render_s_including_round_one"]
        + sum(x["process_wall_s"] for x in r["additional_receipts"].values())
    )
    assert not r["before"]["passed"]
    assert r["after"]["passed"] and len(r["after"]["pairs"]) == 6
    for v in r["after"]["pairs"].values():
        assert v["protocol_passed"] and v["frames"] == 96 and not v["failed_frames"]
        assert min(v["local_floor_by_frame"]) == v["min_block_ssim"]


def test_public_reports_match_recomputed_targets_and_cost():
    from pathlib import Path

    base = Path(__file__).parents[1] / "evidence/29-repair"
    r = json.loads((base / "first.json").read_text())
    b = json.loads((base / "union.json").read_text())
    assert dial_union.select(r) == b["selection"]
    assert sum(x["frame_count"] for x in b["receipts"].values()) == 420
    assert sum(x["process_wall_s"] for x in b["receipts"].values()) == pytest.approx(
        b["total_render_s_including_round_one"]
    )
    for arm in b["arms"].values():
        assert len(arm["pairs"]) == 6
        assert arm["passed"] == all(v["protocol_passed"] for v in arm["pairs"].values())
        for p in arm["pairs"].values():
            assert min(p["local_floor_by_frame"]) == p["min_block_ssim"]
            assert len(p["local_floor_by_frame"]) == p["frames"] == 96
    assert r["patched"]["comparisons"]["s37_vs_s193"]["passed"]
    assert not r["patched"]["whole_take_passed"]
