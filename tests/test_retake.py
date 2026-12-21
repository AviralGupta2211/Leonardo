"""Tiny in-memory exposures only. No Blender, GPU, movie files or subprocesses."""

import hashlib
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from experiments import retake_record as record
from experiments import retake_run as run
from experiments import retake_stage as stage
from experiments.retake_stage import CUE, FRAMES


def sha(rgb):
    return hashlib.sha256(rgb).hexdigest()


def rig(edited):
    rows = []
    for frame in FRAMES:
        p = stage.iris_model.pose(stage.PLAN, frame)
        value = stage.watts(frame, edited)
        rows.append(
            {
                "frame": frame,
                "point": value,
                "evaluated": value,
                "pose": {"key": [*p["key"], value], "eye": list(p["eye"]), "angle": p["driver"]},
                "rig_sha256": sha(bytes([frame])),
            }
        )
    return rows


def test_four_point_edit_and_independent_reopen():
    before, after = rig(False), rig(True)
    points = [NS(co=NS(x=r["frame"], y=r["point"])) for r in before]
    curve = NS(
        keyframe_points=points,
        update=Mock(),
        modifiers=[],
        sampled_points=[],
        data_path="energy",
        array_index=0,
        mute=False,
    )
    bag = NS(fcurves=[curve])
    strip = NS(channelbag={"Key data": bag}.get)
    action = NS(users=2, layers=[NS(strips=[strip])])
    lamp = NS(
        type="AREA",
        users=1,
        use_nodes=False,
        animation_data=NS(action=action, action_slot="Key data", drivers=[], nla_tracks=[]),
    )
    scene = NS(objects={"Key": NS(data=lamp)})
    stage.edit(stage.curve_for(scene))
    curve.update.assert_called_once_with()
    assert [p.co.y for p in points] == [r["point"] for r in after]
    assert [p.co.x for p in points if p.co.y != before[p.co.x - 1]["point"]] == [47, 48, 49, 50]
    stage.check_rows(before, False)
    stage.check_rows(after, True, before)
    lamp.users = 2
    with pytest.raises(ValueError, match="unshared"):
        stage.curve_for(scene)
    lamp.users = 1
    points[51].co.x = 51
    with pytest.raises(ValueError, match="each exposure"):
        stage.curve_for(scene)


@pytest.mark.parametrize(
    "frame,field",
    [
        (1, "point"),
        (46, "evaluated"),
        (48, "rig_sha256"),
        (50, "point"),
        (51, "rig_sha256"),
        (96, "evaluated"),
    ],
)
def test_reject_unplanned_or_missing_edit(frame, field):
    after = rig(True)
    after[frame - 1][field] = "f" * 64 if field == "rig_sha256" else 0
    with pytest.raises(ValueError, match=f"at {frame}"):
        stage.check_rows(after, True, rig(False))


@pytest.mark.parametrize("mode", run.MODES)
def test_control_and_partial_requests(mode):
    job = run.render_job({"mode": mode, "source": {"project": "old"}}, "new")
    assert job["project"] == "new" and job["transport"] == "tga"
    assert job["size"] == [1920, 1080] and not job["save_png"]
    assert (job["samples"], job["seed"], job["adaptive"]) == (8, 37, 0.05)
    assert job["mode"] == ("native" if mode == "full" else mode)
    assert job["frames"] == (list(FRAMES) if mode == "full" else list(CUE))


def rgb(f, edited=False):
    return bytes([f + 100 * (edited and f in CUE)]) * (16 * 16 * 3)


OLD = [rgb(f) for f in FRAMES]
NEW = [rgb(f, True) for f in FRAMES]
FRESH = [(f, rgb(f, True)) for f in CUE]


def test_splice_exact_indices_and_rgb():
    hashes = []
    assert list(run.splice(iter(OLD), iter(FRESH), hashes)) == NEW
    assert hashes == list(map(sha, NEW))


@pytest.mark.parametrize(
    "old, fresh",
    [
        (OLD[:-1], FRESH),
        (OLD + [OLD[0]], FRESH),
        (OLD, FRESH[:-1]),
        (OLD, FRESH[::-1]),
        (OLD, FRESH + [(51, b"")]),
        (OLD, [(47, OLD[46]), *FRESH[1:]]),
    ],
)
def test_bad_streams(old, fresh):
    with pytest.raises(ValueError):
        list(run.splice(iter(old), iter(fresh), []))


def test_replay_quality_includes_both_transitions():
    report = record.compare(NEW, OLD, NEW, True, (16, 16))
    assert report["exact_replay_from_own_original"] == [f for f in FRAMES if f not in CUE]
    assert (
        report["full_control_exact_match_to_original_native"]
        == report["exact_replay_from_own_original"]
    )
    assert report["exact_match_to_edited_native"] == list(FRAMES)
    assert report["quality"]["passed"] and len(report["quality"]["frame_metrics"]) == 96
    broken = NEW.copy()
    for f in CUE:
        broken[f - 1] = bytes([250]) * 768
    quality = record.compare(NEW, OLD, broken, False, (16, 16))["quality"]
    assert {"min_block_ssim", "max_tile_mae", "max_temporal_mae"} <= set(quality["defects"])
    assert [r["frame"] for r in quality["frame_metrics"] if (r["temporal_mae"] or 0) > 0.1] == [
        47,
        51,
    ]


@pytest.mark.parametrize("index", [0, 46, 49, 50, 95])
def test_true_byte_replay_rejects_stale_or_changed_exposure(index):
    wrong = NEW.copy()
    wrong[index] = OLD[index] if index + 1 in CUE else rgb(99)
    with pytest.raises(ValueError, match="Wrong reuse"):
        record.compare(NEW, OLD, wrong, False, (16, 16))


def test_bounded_decoder_checks_even_discarded_frames(monkeypatch, tmp_path):
    movie = tmp_path / "movie.mp4"
    movie.touch()
    monkeypatch.setattr(run, "SIZE", (16, 16))
    monkeypatch.setattr(run.cards_movie, "_probe", lambda *a, **kw: ({}, None))
    monkeypatch.setattr(run.cards_movie, "_decode", lambda path, out: out.write(b"".join(OLD)))
    sink = {
        "probe": {},
        "movie_bytes": 0,
        "movie_sha256": sha(b""),
        "rgb_sha256": list(map(sha, OLD)),
    }
    assert list(run.decoded(tmp_path, sink)) == OLD
    sink["rgb_sha256"][48] = sha(NEW[48])
    with pytest.raises(ValueError, match="49"):
        list(run.decoded(tmp_path, sink))


def test_splice_runs_only_four_finishes(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "timed", lambda *args: None)
    monkeypatch.setattr(run, "decoded", lambda *args: (v for v in OLD))
    monkeypatch.setattr(run, "read", lambda path: {})
    calls = []

    def finish(frame, *args):
        calls.append(frame)
        return NEW[frame - 1], frame

    monkeypatch.setattr(run.window_run, "_finish", finish)
    result = {}
    frames = run.partial([], tmp_path, None, {"frames": list(CUE)}, result, tmp_path, {"sink": {}})
    assert list(frames) == NEW
    assert calls == result["writes"] == list(CUE)
    assert result["rgb_sha256"] == list(map(sha, NEW))


def test_keep_original_intact(tmp_path):
    with pytest.raises(ValueError, match="immutable"):
        run.run(tmp_path, tmp_path / "stage", "full", None)


def test_partial_verification_ties_original_poses_and_movie_to_edited_writes(monkeypatch, tmp_path):
    # Exercise the receipt predicates in memory, never issue a delivery receipt.
    source = {"project": "original"}
    binding = {"source": source, "mode": "native", "blender": "unit"}
    job = run.render_job(binding, "edited")
    plan = run.window_plan.schedule(job, None)
    before, after = rig(False), rig(True)
    settings = {"blender": "unit"}
    rect = plan["rects"][0]
    prior = {
        "settings": settings,
        "writes": [{"pose": r["pose"], "rect": rect} for r in before],
        "sink": {"rgb_sha256": list(map(sha, OLD))},
    }
    worker = {
        "settings": settings,
        "job": job,
        "plan_s": 0.05,
        "plan_sha256": "schedule",
        "writes": [
            {"frame": f, "pose": after[f - 1]["pose"], "seconds": 0.01, "rect": rect} for f in CUE
        ],
    }
    result = {
        "worker": {"wall_s": 1},
        "assembly_wall_s": 2,
        "rgb_sha256": list(map(sha, NEW)),
        "writes": [
            {"frame": f, "guard": {}, "read_s": 0, "finish_s": 0, "rgb_sha256": sha(NEW[f - 1])}
            for f in CUE
        ],
    }
    common = {"project": "edited", "blender": "unit"}
    records = {
        "source.json": source,
        "edit.json": {**common, "source": "original", "before": before},
        "reopen.json": {**common, "after": after},
        "job.json": {**job, "dest": "", "scratch": ""},
        "plan.json": plan,
        "worker.json": worker,
    }
    monkeypatch.setattr(run, "read", lambda path: dict(records[path.name]))
    monkeypatch.setattr(
        run, "digest", lambda path: "edited" if path.suffix == ".blend" else "schedule"
    )
    assert run.verify(tmp_path, binding, prior, result) == worker
    result["rgb_sha256"][0], result["rgb_sha256"][1] = (
        result["rgb_sha256"][1],
        result["rgb_sha256"][0],
    )
    with pytest.raises(ValueError, match="timeline"):
        run.verify(tmp_path, binding, prior, result)
    result["rgb_sha256"] = list(map(sha, NEW))
    worker["writes"][0]["pose"] = before[46]["pose"]
    with pytest.raises(ValueError, match="Wrong exposure"):
        run.verify(tmp_path, binding, prior, result)
    worker["writes"][0]["pose"] = after[46]["pose"]
    prior["writes"][10]["pose"] = before[9]["pose"]
    with pytest.raises(ValueError, match="Original poses"):
        run.verify(tmp_path, binding, prior, result)


def test_failed_cut_guard():
    with pytest.raises(ValueError, match="cut witnesses"):
        run.guard([32, 0, 1920, 1080], {})
    with pytest.raises(ValueError, match="Window guard"):
        run.guard([32, 0, 1920, 1080], {"left": {"max": 10, "edge": 5, "retained": 1}})


@pytest.mark.parametrize("mode", ["full", "interval", "fixed", "native"])
def test_host_finishes_must_fit_in_assembly(mode):
    cost = {"wall_s": 3.5, "cpu_s": 1, "peak_rss_bytes": 1}
    n = 96 if mode == "full" else 4
    timeline = ["test"] * 96
    data = {
        "binding": {"mode": mode},
        "edit": cost,
        "worker": cost,
        "driver_cpu_s": 1,
        "children_cpu_s": 1,
        "assembly_wall_s": 4,
        "prep_s": 4,
        "wall_s": 10,
        "rgb_sha256": timeline,
        "sink": {
            "encode_s": 4,
            "verify_s": 1,
            "wall_s": 5,
            "rgb_sha256": timeline,
            "decoded_rgb_sha256": timeline,
        },
        "writes": [{"read_s": 0.03, "finish_s": 0.01} for _ in range(n)],
    }
    run.check_clock(data)
    # Each finish is feasible in isolation, the series is not.
    for item in data["writes"]:
        item["finish_s"] = 0.02 if mode == "full" else 0.1
    with pytest.raises(ValueError):
        run.check_clock(data)
