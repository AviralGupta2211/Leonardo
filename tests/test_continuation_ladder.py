"""Offline ladder checks with no images or native work."""

import json
from itertools import product

import pytest

from experiments import continuation_ladder as ladder


def test_capture_is_fresh_reversed_and_never_requests_raw(tmp_path, monkeypatch):
    jobs = list(ladder.plan())
    assert len(jobs) == 20
    assert set(dict(jobs)) == {
        f"ladder-{s}-{shot}-{arm}"
        for s, shot, arm in product(
            (37, 271), ("original", "edit"), ("deep4", "full8", "deep8", "full16", "deep16")
        )
    }
    for (tag, first), (other, second) in zip(jobs[:10], reversed(jobs[10:]), strict=True):
        assert tag.replace("-37-", "-271-") == other
        assert first["seed"] == 37 and {**first, "seed": 271} == second
        assert first["capture"] is False and first["selected"] == "1,48,96"
        assert tag.endswith(f"-{first['name']}-{first['policy']}{first['samples']}")

    calls = []
    monkeypatch.setattr(ladder.continuation_run, "run", lambda **kw: calls.append(kw))
    monkeypatch.setattr(ladder, "evaluate", lambda *args: {"tested": True})
    dest = tmp_path / "new.json"
    ladder.main([str(tmp_path), str(tmp_path), str(dest), "--capture"])
    assert json.loads(dest.read_text()) == {"tested": True}
    assert calls == [
        dict(spec, dest=tmp_path / tag, build=tmp_path / "build", finish=tmp_path / "finish")
        for tag, spec in jobs
    ]
    (tmp_path / jobs[-1][0]).mkdir()
    with pytest.raises(ValueError, match="Existing ladder"):
        ladder.capture(tmp_path, tmp_path / "finish")
    assert len(calls) == 20


@pytest.fixture
def study(tmp_path, monkeypatch):
    jobs = dict(ladder.bench.plan())
    jobs.update(ladder.plan())
    seen = []

    def receipt(folder, build, finish):
        assert build == tmp_path / "build" and finish == tmp_path / "output/finish"
        seen.append(folder.name)
        spec = jobs[folder.name]
        mode = ladder.continuation_run.DEPTHS[spec["policy"]]
        frames = ladder.bench.frames(spec["selected"])
        writes = []
        for frame in frames:
            trace = spec["samples"] + frame if frame in (1, 48, 96) else 100000
            gpu = {
                "device": "mock",
                "trace_s": trace,
                "reconstruction_span_s": mode,
                "display_s": 1,
            }
            writes.append({"frame": frame, "sha256": "pin", "worker": gpu})
        fixed = spec["policy"] in ladder.continuation_run.FIXED
        return dict(
            spec,
            project=spec["name"],
            triangles="mesh",
            build="build",
            code={"agx.png": "lut"},
            frames=frames,
            size=[1920, 1080],
            mode=mode,
            profile=2,
            writes=writes,
            probability=None if fixed else spec["probability"],
            coin_seed=None if fixed else spec["coin_seed"],
        )

    monkeypatch.setattr(ladder.verify, "receipt", receipt)
    monkeypatch.setattr(ladder, "digest", lambda path: "pin")
    monkeypatch.setattr(ladder.continuation_run, "run", lambda **kw: pytest.fail("render"))
    return [str(tmp_path / item) for item in ("", "output", "ladder.json")], seen


def test_evaluation_pairs_by_pose_and_reuses_only_full4(study, monkeypatch):
    args, seen = study
    probes = []

    def compare(path, a, b):
        assert len(seen) == 44
        assert path.name == a.name == b.name
        tag, frame = path.parent.name, int(path.stem[-4:])
        assert tag.startswith("ladder-") or tag.endswith("-full")
        assert frame in (1, 48, 96)
        probes.append(path)
        bad = tag.endswith("-full") or tag.startswith("ladder-37-") and tag.endswith("-deep4")

        def spatial(floor):
            row = {
                "frame": frame,
                "luma_mae": 0.01,
                "rgb_mae": 0.01,
                "max_tile_mae": 0.03,
                "temporal_mae": None,
                "ssim": 0.99,
                "min_block_ssim": floor,
                "peak_rgb8": 10,
            }
            ladder.quality._gates(row)
            return row

        box = [0, 0, 16, 16]
        n = int(bad)
        return {
            "a": spatial(0.8 if bad else 1),
            "b": spatial(0.8 if bad else 1),
            "ab": spatial(1),
            "references_qualified": True,
            "protocol_passed": None,
            "speed_credit": False,
            "missing_references": [],
            "thresholds": ladder.scoring.LIMITS,
            "blocks": 8160,
            "failures_xa": n,
            "failures_xb": n,
            "failures_ab": 0,
            "failures_both": n,
            "failures_both_with_agreement": n,
            "recurrent": n,
            "recurrent_xyxy": [box] if bad else [],
            "disagreement_xyxy": [],
            "worst_recurrent_xyxy": box if bad else None,
            "worst_recurrent_ssim": 0.8 if bad else None,
            "noise_floor": 0,
            "signed_mse": 0.001 * n,
            "mse_xa": 0.001 * n,
            "mse_xb": 0.001 * n,
        }

    monkeypatch.setattr(ladder.quality, "compare", compare)
    ladder.main(args)
    with open(args[2], encoding="utf-8") as stream:
        report = json.load(stream)
    assert len(set(seen)) == 44 and len(set(probes)) == len(probes) == 72
    assert len(report["runs"]) == 24 and len(report["controls"]) == 6
    settings = report["settings"]["arms"]
    assert settings["full4"]["batch_size"] == 9 and settings["deep4"]["batch_size"] == 3
    assert settings["deep4"]["mode"] == 3 and settings["full8"]["mode"] == 2
    assert report["speed_credit"] is False and report["protocol_passed"] is None
    baseline, deep = (report["summary"][k] for k in ("full4", "deep4"))
    assert baseline["recurrent"] == 12 and deep["recurrent"] == 6
    assert deep["recurrent_union"] == 6 and deep["recurrent_intersection"] == 0
    assert deep["vs_full"]["wins"] == 6 and deep["vs_full"]["common_wins"] == 0
    assert len(deep["gates"]) == 6 and deep["gates"]["max_temporal_mae"] is None
    assert baseline["mean_gpu_stages"]["trace_s"] == pytest.approx(4 + 145 / 3)
    assert report["summary"]["deep16"]["mean_gpu_delta_vs_full4"] == {
        "trace_s": 12,
        "reconstruction_span_s": 1,
        "display_s": 0,
    }
    assert report["results"]["deep4"][1]["seeds"][0]["gpu_delta_vs_full4"]["trace_s"] == 0
    with pytest.raises(ValueError, match="new report"):
        ladder.main([*args, "--capture"])


@pytest.mark.parametrize(
    "key,bad",
    [
        ("mode", 2),
        ("samples", 8),
        ("capture", True),
        ("project", "wrong"),
        ("frames", [1, 48]),
        ("device", "other"),
    ],
)
def test_mismatched_runs_fail_before_scoring(study, monkeypatch, key, bad):
    args, _ = study
    receipt = ladder.verify.receipt

    def changed(folder, *paths):
        row = receipt(folder, *paths)
        if folder.name == "ladder-37-original-deep4":
            target = row["writes"][0]["worker"] if key == "device" else row
            target[key] = bad
        return row

    monkeypatch.setattr(ladder.verify, "receipt", changed)
    monkeypatch.setattr(ladder.quality, "compare", lambda *args: pytest.fail("scored"))
    with pytest.raises(ValueError):
        ladder.main(args)


def test_screen_must_be_complete_even_for_unscored_arms(study, monkeypatch):
    args, seen = study
    checked = ladder.bench.checked

    def missing(parent, finish):
        for tag, receipt in checked(parent, finish):
            if tag != "37-edit-extra":
                yield tag, receipt

    monkeypatch.setattr(ladder.bench, "checked", missing)
    with pytest.raises(ValueError, match="Missing runs"):
        ladder.main(args)
    assert len(seen) == 24


def test_changed_full4_frame_fails_before_publication(study, monkeypatch, tmp_path):
    args, _ = study
    changed = tmp_path / "37-original-full/frame_0001.png"
    monkeypatch.setattr(ladder, "digest", lambda path: "changed" if path == changed else "pin")
    monkeypatch.setattr(ladder.quality, "compare", lambda *paths: {})
    with pytest.raises(ValueError, match="candidate changed"):
        ladder.main(args)
    assert not (tmp_path / "ladder.json").exists()
