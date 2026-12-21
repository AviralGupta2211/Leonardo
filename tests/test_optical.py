"""Exercise the real file checks and metrics with synthetic worker receipts only."""

import hashlib
import sys

import pytest

from experiments import (
    iris_model,
    iris_run,
    prism_crop,
    prism_cycles,
    stream_sink,
    window_film,
    window_plan,
    window_record,
    window_run,
)
from experiments import optical_record as record
from experiments import optical_run as run
from experiments.alloy_cycles import BOUNCES, LOOK, digest, write
from experiments.lathe_record import read


def process(wall=1):
    return {"wall_s": wall, "cpu_s": 1, "peak_rss_bytes": 100}


def build(shot, stage, blender):
    stage.mkdir()
    job = iris_run.source(shot)
    write(stage / "job.json", dict(job, dest=str(stage)))
    (stage / "recipe.json").write_bytes(iris_run.recipe(shot))
    project = stage / "interval.blend"
    project.write_text(stage.parent.name)
    worker = {
        "job": job,
        "derived": digest(project),
        "blender": "4.5",
        "poses_checked": 96,
        "inventory": {"meshes": 12, "lights": 3, "vertices": 200, "polygons": 100},
    }
    for name in ("worker", "reopen"):
        write(stage / f"{name}.json", worker)
    result = dict(
        worker,
        worker=process(),
        audit=process(),
        wall_s=3,
        driver_cpu_s=0.1,
        worker_sha256=digest(stage / "worker.json"),
        audit_sha256=digest(stage / "reopen.json"),
        job_sha256=digest(stage / "job.json"),
    )
    write(stage / "result.json", result)
    return result


def pixels(name):
    for frame in window_plan.FRAMES:
        code = 255 if name == "prism-edit" and frame == 96 else frame
        yield bytes([code]) * (16 * 16 * 3)


def pose(shot, frame):
    p = iris_model.pose(iris_model.plan(shot), frame)
    return {"eye": list(p["eye"]), "angle": p["driver"], "key": [*p["key"], p["watts"]]}


def movie(args):
    dest = args.dest
    dest.mkdir()
    _, source = window_run.inputs(args.stage)
    prism = args.mode == "interval"
    job = (prism_crop if prism else window_run).make_job(source, args)
    assert job["frames"] == list(range(1, 97)) and job["size"] == [1920, 1080]
    assert job["transport"] == "tga" and job["samples"] == 8
    write(dest / "job.json", dict(job, dest=str(dest), scratch=str(dest / "tmp")))
    bounds, guard = None, {}
    if args.mode != "native":
        bounds = [[200, 100, 1670, 900]] * 48 + [[100, 80, 1730, 980]] * 48
        guard = {
            side: {"max": 1, "edge": 1, "retained": 0}
            for side in ("left", "right", "top", "bottom")
        }
    if prism:
        assert (args.runs, args.margin, args.context) == (2, 24, 40)
        plan = prism_cycles.schedule(job, bounds)
    else:
        plan = window_plan.schedule(job, bounds)
    write(dest / "plan.json", plan)
    settings = {
        "blender": "4.5",
        "meshes": 12,
        "device": "GPU",
        "compute_device_type": "METAL",
        "devices": ["test"],
        "samples": 8,
        "seed": 37,
        "use_animated_seed": False,
        "use_adaptive_sampling": True,
        "threshold": 0.05,
        "denoise": True,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "prefilter": "ACCURATE",
        "quality": "HIGH",
        "guides": "RGB_ALBEDO_NORMAL",
        "layer_denoise": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": BOUNCES,
        "view": "AgX",
        "look": LOOK,
        "camera": "Track",
        "format": "TARGA_RAW",
        "sampling_pattern": "test",
    }
    rows = [
        {"frame": f, "rect": plan["rects"][f - 1], "pose": pose(job["shot"], f), "seconds": 0.1}
        for f in job["frames"]
    ]
    worker = {
        "job": job,
        "writes": rows,
        "settings": settings,
        "plan_s": 0.1,
        "plan_sha256": digest(dest / "plan.json"),
    }
    if prism:
        worker["geometry"] = bounds
    write(dest / "worker.json", worker)
    hashes = [hashlib.sha256(rgb).hexdigest() for rgb in pixels(dest.parent.name)]
    archive = dest / "movie.mp4"
    archive.write_text("synthetic")
    sink = {
        "movie_sha256": digest(archive),
        "movie_bytes": archive.stat().st_size,
        "rgb_sha256": hashes,
        "decoded_rgb_sha256": hashes,
        "wall_s": 14,
        "encode_s": 12,
        "verify_s": 1,
    }
    result = dict(
        worker,
        worker=process(11),
        sky_rgb=list(window_film.SKY),
        trim=window_film.TRIM,
        prep_s=0.1,
        wall_s=15,
        driver_cpu_s=0.1,
        children_cpu_s=2,
        sink=sink,
        fraction=plan["fraction"],
        planned_fraction=plan["fraction"],
        rect_runs=plan["rect_runs"],
        size_runs=plan["size_runs"],
        unique_rgb=96,
        job_sha256=digest(dest / "job.json"),
        worker_sha256=digest(dest / "worker.json"),
    )
    result["writes"] = [
        dict(
            r,
            guard=guard,
            read_s=0.01,
            finish_s=0.01,
            duplicate_of=None,
            rgb_sha256=sha,
            sha256=None,
        )
        for r, sha in zip(rows, hashes, strict=True)
    ]
    write(dest / "result.json", result)
    return result


def prism_movie(args):
    assert stream_sink is run.duet
    return movie(args)


@pytest.fixture
def deliver(tmp_path, monkeypatch):
    # Simulate the parent/child boundary in process. No binaries or codecs.
    def timed(command, stdin, stdout, stderr):
        assert command[:3] == [sys.executable, "-m", "experiments.optical_run"]
        assert command[-1] == "--inner"
        monkeypatch.setattr(run, "perf_counter", iter([0, 1, 5, 21, 22]).__next__)
        run.main(command[3:])
        return dict(process(25), cpu_s=6)

    monkeypatch.setattr(run.dispatch_run, "swap", lambda: None)
    monkeypatch.setattr(run.paper_series, "_timed", timed)
    monkeypatch.setattr(iris_run, "build", build)
    monkeypatch.setattr(window_run, "render", movie)
    monkeypatch.setattr(prism_crop, "render", prism_movie)
    monkeypatch.setattr(window_record, "SIZE", (16, 16))
    monkeypatch.setattr(
        window_record.stream_record, "decode", lambda path, receipt: pixels(path.parent.parent.name)
    )

    def launch(shot="original", route="native"):
        root = tmp_path / f"{route}-{shot}"
        run.main([shot, route, "unused", str(root)])
        return root

    return launch


def test_routes_and_failed_evidence(deliver, tmp_path):
    for shot in run.SHOTS:
        for route in ("native", "prism"):
            deliver(shot, route)
    output = tmp_path / "partial.json"
    assert record.main([str(tmp_path), str(output), "--routes", "native", "prism"]) == 1
    report = read(output)
    assert set(report["routes"]) == {"native", "prism"}
    assert report["routes"]["native"]["wall_s"] == 50
    assert report["shots"]["original"]["arms"][1]["quality"]["passed"]
    failed = report["shots"]["edit"]["arms"][1]
    assert failed["window"]["size_runs"] == 2 and failed["border_changes"] == [49]
    assert not failed["quality"]["passed"] and failed["quality"]["worst_frame"] == 96
    assert failed["pixel_identical_frames"] == list(range(1, 96))
    assert failed["clock"]["wall_s"] == 25 and failed["render_archive_s"] == 16
    assert prism_movie.__globals__["stream_sink"] is stream_sink
    with pytest.raises(FileExistsError):
        record.main([str(tmp_path), str(output)])
    for shot in run.SHOTS:
        deliver(shot, "fixed")
    assert record.study(tmp_path)["routes"]["fixed"]["quality_passed"]


def test_fresh_project_and_pins(deliver, monkeypatch):
    root = deliver()
    with pytest.raises(FileExistsError):
        deliver()
    row = record.inspect(root, "original", "native")
    second = record.inspect(deliver(route="fixed"), "original", "fixed")
    record.check_independent([row, second])
    with pytest.raises(ValueError, match="Reused"):
        record.check_independent([row, dict(second, project=row["project"])])
    with monkeypatch.context() as patch:
        patch.setattr(run, "recipe", dict)
        with pytest.raises(ValueError, match="kernels"):
            record.inspect(root, "original", "native")
    (root / "stage/interval.blend").write_bytes(b"changed")
    with pytest.raises(ValueError):
        record.inspect(root, "original", "native")


@pytest.mark.parametrize("routes", [("native",), ("fixed", "prism"), ("native", "prism", "prism")])
def test_requires_matched_pair(tmp_path, routes):
    with pytest.raises(ValueError, match="native"):
        record.study(tmp_path, routes)


def test_all_poses_and_route(deliver, monkeypatch):
    root = deliver()
    with pytest.raises(ValueError, match="job"):
        run.checked(root, "original", "fixed")
    original = iris_model.pose

    def changed(plan, frame):
        p = original(plan, frame)
        if frame == 95:
            p["watts"] += 1
        return p

    monkeypatch.setattr(iris_model, "pose", changed)
    with pytest.raises(ValueError, match="frame 95"):
        record.inspect(root, "original", "native")


@pytest.mark.parametrize(
    "keys,value",
    [
        (("clock", "wall_s"), 21),
        (("clock", "cpu_s"), 4),
        (("stage", "audit", "wall_s"), 3),
        (("window", "sink", "verify_s"), 3),
        (("window", "worker", "peak_rss_bytes"), 101),
        (("render_archive_s",), 14),
        (("readback_s",), 0),
    ],
)
def test_nested_costs(deliver, keys, value):
    row = record.inspect(deliver(), "original", "native")
    part = row
    for k in keys[:-1]:
        part = part[k]
    part[keys[-1]] = value
    with pytest.raises(ValueError):
        record.check_clock(row["clock"], row, row["stage"], row["window"])


def test_damaged_decode_rejected(deliver, tmp_path, monkeypatch):
    deliver()
    deliver(route="fixed")

    def damaged(path, receipt):
        for frame, rgb in enumerate(pixels(path.parent.parent.name), 1):
            yield bytes(len(rgb)) if frame == 96 and "fixed" in path.parent.parent.name else rgb

    monkeypatch.setattr(window_record.stream_record, "decode", damaged)
    with pytest.raises(ValueError, match="Changed decoded image"):
        record.compare_shot(tmp_path, "original", ["native", "fixed"])


def test_recheck_after_last_comparison(deliver, tmp_path, monkeypatch):
    for shot in run.SHOTS:
        deliver(shot)
        deliver(shot, "fixed")
    output = tmp_path / "passing.json"
    args = [str(tmp_path), str(output), "--routes", "native", "fixed"]
    assert record.main(args) == 0
    summary = read(output)["routes"]["fixed"]
    assert summary["wall_s"] == sum(summary["phases_s"].values()) == 50
    assert 0 < summary["film_fraction"]["edit"] < 1
    original = record.compare_shot

    def changed(root, shot, routes):
        result = original(root, shot, routes)
        if shot == "edit":
            (root / "native-original/stage/recipe.json").write_text("{}")
        return result

    monkeypatch.setattr(record, "compare_shot", changed)
    with pytest.raises(ValueError, match="Changed iris recipe"):
        record.study(tmp_path, ["native", "fixed"])


def test_changed_worker_during_delivery(deliver, tmp_path, monkeypatch):
    def changed(args):
        result = movie(args)
        (args.dest / "worker.json").write_text("{}")
        return result

    monkeypatch.setattr(window_run, "render", changed)
    with pytest.raises(ValueError, match="Changed worker"):
        deliver()
    root = tmp_path / "native-original"
    assert (root / "movie/result.json").exists()
    assert not (root / "clock.json").exists()
    assert not (root / "delivery.json").exists()
