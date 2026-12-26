"""Small deterministic receipt and metric doubles. No PNGs, renderer or native worker."""

import json
from hashlib import sha256
from types import SimpleNamespace

import pytest

from experiments import continuation_bench as bench
from experiments import continuation_score as score

LAST = [1904, 1072, 1920, 1080]
DISPUTED = [160, 0, 176, 16]


def box(i):
    return LAST if i == 7 else [i * 16, 0, (i + 1) * 16, 16]


def pin(path):
    return sha256(f"{path.parent.name}/{path.name}".encode()).hexdigest()


def spatial(frame, floor):
    gates = {k: True for k in score.LIMITS}
    gates.update(max_temporal_mae=None, min_block_ssim=floor >= 0.92)
    return {
        "frame": frame,
        "luma_mae": 0.01,
        "rgb_mae": 0.02,
        "max_tile_mae": 0.15,
        "temporal_mae": None,
        "ssim": 0.92,
        "min_block_ssim": floor,
        "peak_rgb8": 230,
        "gates": gates,
        "private": "unpublished",
    }


def comparison(arm, shot, frame, seed):
    # The intersections lose blocks 0 and 1. Only 0 was fixed at both seeds.
    first = seed == 37
    indices = (0, 1, 2, 3) if first else (0, 1, 2, 4)
    signed = 0.0
    if arm == "adaptive":
        indices = (2, 3, 5) if first else (1, 2, 5, 7)
        signed = -0.00001 if first else 0.00001
    if arm == "extra" or (arm == "tiered" and first):
        indices = ()
    blocks = [box(i) for i in indices]
    floor = 0.4 if blocks else 0.96
    if (arm, shot, frame, seed) == ("adaptive", "edit", 48, 271):
        floor = -0.5
    side = spatial(frame, floor)
    if arm == "adaptive":
        side["ssim"] = 0.94
    return {
        "blocks": 8160,
        "thresholds": dict(score.LIMITS),
        "missing_references": [],
        "protocol_passed": None,
        "speed_credit": False,
        "references_qualified": False,
        "a": dict(side),
        "b": dict(side),
        "ab": spatial(frame, 0.75),
        "signed_mse": signed,
        "noise_floor": 0.0001,
        "mse_xa": 0.0001 + signed,
        "mse_xb": 0.0001 + signed,
        "failures_xa": len(blocks),
        "failures_xb": len(blocks),
        "failures_both": len(blocks),
        "failures_both_with_agreement": len(blocks),
        "failures_ab": 1,
        "disagreement_xyxy": [DISPUTED],
        "recurrent": len(blocks),
        "recurrent_xyxy": blocks,
        "worst_recurrent_xyxy": blocks[-1] if blocks else None,
        "worst_recurrent_ssim": floor if blocks else None,
        "extra": "unpublished",
    }


@pytest.fixture
def study(tmp_path, monkeypatch):
    parent, root = tmp_path / "private-bench", tmp_path / "private-output"
    jobs = dict(bench.plan())
    calls, probes = [], []

    def receipt(folder, build, finish):
        assert folder.parent == parent and build == parent / "build" and finish == root / "finish"
        calls.append(folder.name)
        spec = jobs[folder.name]
        simple = spec["policy"] in ("full", "shallow")
        frames = [1, 47, 48, 49, 58, 59, 68, 69, 96]
        return {
            **spec,
            "frames": frames,
            "size": [1920, 1080],
            "project": "project-" + spec["name"],
            "triangles": spec["name"],
            "build": "build",
            "code": {"agx.png": "lut"},
            "probability": None if simple else spec["probability"],
            "coin_seed": None if simple else spec["coin_seed"],
            "writes": [
                {
                    "frame": f,
                    "worker": {"device": "unpublished"},
                    "sha256": pin(folder / f"frame_{f:04d}.png"),
                }
                for f in frames
            ],
        }

    def compare(candidate, a, b):
        assert len(calls) >= 24
        seed, shot, arm = candidate.parent.name.split("-")
        frame = int(candidate.stem.split("_")[1])
        assert candidate.parent.parent == parent and frame in (1, 48, 96)
        assert a == root / "forge/hero" / f"seed101{shot}" / candidate.name
        assert b == root / "forge/hero" / f"seed211{shot}" / candidate.name
        probes.append((arm, shot, frame, int(seed)))
        return comparison(*probes[-1])

    monkeypatch.setattr(bench.continuation_verify, "receipt", receipt)
    monkeypatch.setattr(score.quality, "compare", compare)
    monkeypatch.setattr(score, "digest", pin)
    dest = tmp_path / "quality.json"
    return SimpleNamespace(
        parent=parent,
        root=root,
        dest=dest,
        calls=calls,
        probes=probes,
        args=[str(p) for p in (parent, root, dest)],
    )


def test_cli_checks_all_runs_scores_only_pinned_poses_and_emits_compact_json(study, monkeypatch):
    score.main(study.args)
    data = study.dest.read_bytes()
    report = json.loads(data)
    assert len(data) < 330_000
    assert len(study.calls) == len(set(study.calls)) == 24
    assert len(study.probes) == len(set(study.probes)) == 72
    assert report["protocol_passed"] is None and report["speed_credit"] is False
    assert report["settings"]["unscored_frames"] == [47, 49, 58, 59, 68, 69]
    assert report["settings"]["samples"]["extra"] == 6
    assert report["settings"]["policy"]["extra"] == "shallow"
    assert len(report["controls"]) == 6
    assert all(not p["references_qualified"] for p in report["controls"])
    for unwanted in (b"private-", b"unpublished", b'"recurrent_xyxy"', b"disagreement_xyxy"):
        assert unwanted not in data
    assert len(report["summary"]) == len(report["results"]) == 6
    for arm, poses in report["results"].items():
        assert len(poses) == 6
        for pose in poses:
            assert [r["seed"] for r in pose["seeds"]] == [37, 271]
            for row in pose["seeds"]:
                name = f"{row['seed']}-{pose['shot']}-{arm}"
                assert row["run_id"] == name
                assert row["sha256"] == pin(study.parent / name / f"frame_{pose['frame']:04d}.png")
                for obj in (row["a"], row["b"], row, report["summary"][arm]):
                    assert len(obj["gates"]) == 6 and obj["gates"]["max_temporal_mae"] is None
                    assert obj["gates"]["min_ssim"] and obj["gates"]["max_tile_mae"]
    with pytest.raises(ValueError, match="new report"):
        score.main(study.args)
    jobs = list(bench.plan())
    monkeypatch.setattr(bench, "plan", lambda: reversed(jobs))
    again = study.dest.with_name("again.json")
    score.main([*study.args[:2], str(again)])
    assert data == again.read_bytes()


def test_registered_counts_paired_differences_and_worst_seed(study):
    report = score.score(study.parent, study.root)
    summary = report["summary"]
    arm = summary["adaptive"]
    assert arm["seed_blocks"] == 12 * 8160 and arm["pose_blocks"] == 6 * 8160
    assert arm["disagreement_intersection"] == arm["disagreement_union"] == 6
    assert arm["failures_ab"] == 12
    assert arm["recurrent"] == 42 and summary["full"]["recurrent"] == 48
    assert arm["recurrent_intersection"] == 12 and arm["recurrent_union"] == 30
    assert arm["worst_recurrent"] == {
        "shot": "edit",
        "frame": 48,
        "seed": 271,
        "ssim": -0.5,
        "xyxy": LAST,
    }
    assert arm["gates"]["min_block_ssim"] is False
    assert summary["extra"]["worst_recurrent"] is None
    assert summary["extra"]["gates"]["min_block_ssim"] is True
    assert summary["tiered"]["recurrent_intersection"] == 0
    assert summary["tiered"]["recurrent_union"] == 24
    vs = arm["vs_full"]
    assert (vs["wins"], vs["losses"], vs["retained"]) == (24, 18, 24)
    assert vs["common_wins"] == vs["common_losses"] == 6
    assert vs["delta_intersection"] == -6 and vs["delta_union"] == 0
    assert (vs["intersection_wins"], vs["intersection_losses"]) == (12, 6)
    assert (vs["union_wins"], vs["union_losses"]) == (12, 12)
    assert vs["delta"]["recurrent"] == -6 and vs["delta"]["min_block_ssim"] == -0.9
    assert vs["paired_counts"]["signed_mse"] == {
        "wins": 6,
        "losses": 6,
        "ties": 0,
        "common_wins": 0,
        "common_losses": 0,
    }
    assert vs["paired_counts"]["min_block_ssim"]["losses"] == 1
    assert vs["paired_counts"]["min_ssim"]["common_wins"] == 6
    first = report["results"]["adaptive"][0]
    assert first["seeds"][0]["signed_mse"] == -0.00001
    assert first["worst_recurrent"] == {"seed": 37, "ssim": 0.4, "xyxy": box(5)}
    assert first["seeds"][1]["worst_recurrent_xyxy"] == LAST
    assert summary["full"]["vs_full"]["paired_counts"]["recurrent"]["ties"] == 12


def test_spatially_qualified_references_still_give_no_credit(study, monkeypatch):
    compare = score.quality.compare

    def agreed(*paths):
        row = compare(*paths)
        row.update(
            ab=spatial(row["ab"]["frame"], 0.92),
            references_qualified=True,
            failures_ab=0,
            disagreement_xyxy=[],
        )
        return row

    monkeypatch.setattr(score.quality, "compare", agreed)
    report = score.score(study.parent, study.root)
    assert all(c["references_qualified"] for c in report["controls"])
    assert report["summary"]["extra"]["disagreement_union"] == 0
    assert report["summary"]["extra"]["gates"]["max_temporal_mae"] is None
    assert report["protocol_passed"] is None and report["speed_credit"] is False


@pytest.mark.parametrize("issue", ["missing", "duplicate", "wrong samples", "frame", "mixed"])
def test_incomplete_or_mixed_receipts_stop_before_scoring(study, monkeypatch, issue):
    checked = bench.checked

    def damaged(parent, finish):
        rows = list(checked(parent, finish))
        if issue == "missing":
            rows.pop()
        elif issue == "duplicate":
            rows.append(rows[0])
        elif issue == "wrong samples":
            rows[-1][1]["samples"] = 5
        elif issue == "frame":
            rows[-1][1]["writes"][0]["frame"] = 48
        else:
            rows[-1][1]["build"] = "other"
        yield from rows

    monkeypatch.setattr(bench, "checked", damaged)
    with pytest.raises(ValueError):
        score.main(study.args)
    assert not study.probes and not study.dest.exists()


@pytest.mark.parametrize(
    "issue",
    [
        "missing",
        "mixed",
        "duplicate",
        "overlap",
        "off grid",
        "speed",
        "temporal",
        "wrong frame",
        "nonfinite",
        "wrong worst",
        "threshold",
        "qualified",
        "count",
    ],
)
def test_rejects_invalid_comparisons_without_publication(study, monkeypatch, issue):
    compare = score.quality.compare

    def damaged(*paths):
        row = compare(*paths)
        if issue == "missing":
            row["missing_references"] = ["b"]
        elif issue == "mixed" and len(study.probes) == 2:
            row["disagreement_xyxy"] = [[0, 16, 16, 32]]
        elif issue == "duplicate":
            row["recurrent_xyxy"].append(box(0))
        elif issue == "overlap":
            row["disagreement_xyxy"] = [box(0)]
        elif issue == "off grid":
            row["recurrent_xyxy"][0] = [0, 0, 17, 16]
        elif issue == "speed":
            row["speed_credit"] = True
        elif issue == "temporal":
            row["b"]["temporal_mae"] = 0.0
        elif issue == "wrong frame":
            row["ab"]["frame"] = 49
        elif issue == "nonfinite":
            row["mse_xa"] = float("nan")
        elif issue == "wrong worst":
            row["worst_recurrent_xyxy"] = DISPUTED
        elif issue == "threshold":
            row["thresholds"]["min_ssim"] = 0.75
        elif issue == "qualified":
            row["references_qualified"] = True
        elif issue == "count":
            row["failures_xa"] = 8161
        return row

    monkeypatch.setattr(score.quality, "compare", damaged)
    with pytest.raises(ValueError):
        score.main(study.args)
    assert not study.dest.exists()


@pytest.mark.parametrize("candidate", [True, False])
def test_rechecks_pins_before_publication(study, monkeypatch, candidate):
    def changed(path):
        is_candidate = path.parent.parent == study.parent
        if candidate == is_candidate and study.probes:
            return "f" * 64
        return pin(path)

    monkeypatch.setattr(score, "digest", changed)
    with pytest.raises(ValueError, match="changed"):
        score.main(study.args)
    assert not study.dest.exists()
