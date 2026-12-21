"""Studio protocol tests with synthetic projects, clocks and 16x16 RGB readbacks."""

import hashlib
import json
import sys
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from experiments import (
    forge_design,
    forge_stage,
    interval_run,
    interval_stage,
    paper_series,
    rapidbuild,
    window_plan,
    window_record,
    window_run,
)
from experiments import studio_record as record
from experiments import studio_run as run
from experiments.halo_run import digest, write
from experiments.lathe_record import read


def fake_build(root, shot, payload, preset, blender, *, export, lens=59):
    assert preset == "hero" and export is False and blender == Path("blender")
    design = root / "design"
    design.mkdir()
    plan = forge_design.read_plan(payload)
    source = design / f"{shot}.json"
    source.write_bytes(payload)
    project = source.with_suffix(".blend")
    project.write_bytes(root.name.encode())
    report = design / f"{shot}-report.json"
    measured = report.with_suffix(".measured.json")
    write(measured, {"goal": plan["goal"]})
    write(
        report,
        {
            "passed": True,
            "failures": [],
            "frames_checked": 96,
            "blender": [4, 5, 18],
            "blend_sha256": digest(project),
            "plan_sha256": digest(source),
            "measured_sha256": digest(measured),
            "lens_mm": lens,
        },
    )
    build = rapidbuild._verify(source, report, payload, plan, digest(project), {})
    timing = {
        "stage_s": 1,
        "audit_s": 1,
        "inspect_s": 1,
        "certify_s": 1,
        "extract_s": 0,
        "wall_s": 5,
    }
    build.update(preset=preset, timing=timing, triangles=None)
    write(design / f"{shot}-receipt.json", build)
    return build


def save_worker(dest, worker, **extras):
    write(dest / "worker.json", worker)
    result = dict(
        worker,
        worker_sha256=digest(dest / "worker.json"),
        job_sha256=digest(dest / "job.json"),
        wall_s=6,
        driver_cpu_s=1,
        worker={"cpu_s": 1, "peak_rss_bytes": 123, "wall_s": 4},
    )
    result.update(extras)
    write(dest / "result.json", result)
    return result


def fake_stage(args):
    dest = args.dest
    dest.mkdir()
    job = dict(record.alloy_control.inputs(args.design, args.shot), mode="build")
    write(dest / "job.json", dict(job, dest=str(dest)))
    project = dest / "interval.blend"
    project.write_bytes(job["project"].encode())
    return save_worker(dest, {"job": job, "derived": digest(project), "blender": "4.5.18 LTS"})


def pixels(frame):
    return bytes([frame, 0, 1]) * 256


def fake_render(args, *, change=None):
    dest = args.dest
    dest.mkdir()
    _, source = window_run.inputs(args.stage)
    job = window_run.make_job(source, args)
    assert job["size"] == [1920, 1080] and job["samples"] == 8
    assert job["movie"] and job["transport"] == "tga" and not job["save_png"]
    assert job["frames"] == list(range(1, 97))
    write(dest / "job.json", dict(job, dest=str(dest), scratch="temporary"))
    bounds = None if args.mode == "native" else [[0, 0, 1920, 1080]] * 96
    if change == "bounds":
        bounds[30] = [1, 0, 1920, 1080]
    schedule = window_plan.schedule(job, bounds)
    write(dest / "plan.json", schedule)
    settings = {
        "device": "GPU",
        "devices": ["other" if change == "device" else "test"],
        "compute_device_type": "METAL",
        "samples": 8,
        "seed": 37,
        "use_animated_seed": False,
        "use_adaptive_sampling": True,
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
        "bounces": window_run.BOUNCES,
        "view": "AgX",
        "look": window_run.LOOK,
        "camera": "Track",
        "format": "TARGA_RAW",
        "sampling_pattern": "AUTOMATIC",
        "meshes": 26,
        "threshold": 0.05,
        "blender": "4.5.18 LTS",
    }
    plan = read(dest.parent / "design" / (job["shot"] + ".json"))
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    rows, hashes, writes = [], [], []
    for f in job["frames"]:
        t = (f - 1) / 95
        _, _, key, power = forge_stage.motion(t, width, "hero")
        eye = interval_stage.camera_pose(f, width + 0.86)[0]
        pose = {"eye": list(eye), "key": [*key, power], "angle": t * plan["wheels"][0]["omega"]}
        if change == "pose" and f == 48:
            pose["angle"] += 1e-7
        row = {"frame": f, "pose": pose, "seconds": 0.01, "rect": schedule["rects"][f - 1]}
        rows.append(row)
        sample = 250 if change == "defect" and f == 48 else f
        hashes.append(hashlib.sha256(pixels(sample)).hexdigest())
        writes.append(
            dict(
                row,
                guard={},
                rgb_sha256=hashes[-1],
                duplicate_of=None,
                sha256=None,
                read_s=0.001,
                finish_s=0.001,
            )
        )
    movie = dest / "movie.mp4"
    movie.write_bytes(b"stub")
    sink = {
        "rgb_sha256": hashes,
        "decoded_rgb_sha256": hashes,
        "movie_bytes": 4,
        "movie_sha256": digest(movie),
        "wall_s": 5,
        "encode_s": 4.5,
        "verify_s": 0.4,
    }
    worker = {
        "job": job,
        "settings": settings,
        "plan_s": 0.1,
        "writes": rows,
        "plan_sha256": digest(dest / "plan.json"),
    }
    return save_worker(
        dest,
        worker,
        writes=writes,
        sky_rgb=list(window_run.window_film.SKY),
        trim=window_run.window_film.TRIM,
        planned_fraction=1,
        fraction=1,
        unique_rgb=96,
        size_runs=1,
        rect_runs=1,
        prep_s=0.1,
        children_cpu_s=2,
        sink=sink,
    )


@pytest.fixture
def simulate(monkeypatch, tmp_path):
    monkeypatch.setattr(forge_design, "inspect", lambda obs: {"passed": True})
    monkeypatch.setattr(forge_design, "certify", lambda obs: {"passed": True})
    monkeypatch.setattr(rapidbuild, "build", fake_build)
    monkeypatch.setattr(interval_run, "build", fake_stage)
    monkeypatch.setattr(window_run, "render", fake_render)
    monkeypatch.setattr(window_record, "SIZE", (16, 16))
    monkeypatch.setattr(
        window_record.stream_record, "decode", lambda path, sink: map(pixels, range(1, 97))
    )
    monkeypatch.setattr(run.dispatch_run, "swap", lambda: "test")
    monkeypatch.setattr(run, "perf_counter", iter(range(0, 1000, 10)).__next__)

    def timed(command, stdin, stdout, stderr):
        assert command[:3] == [sys.executable, "-m", "experiments.studio_run"]
        assert command[-1] == "--inner" and stdout is stderr
        run.main(command[3:])
        return {"wall_s": 51, "cpu_s": 12, "peak_rss_bytes": 456}

    monkeypatch.setattr(paper_series, "_timed", timed)

    def create(shot="original", route="native"):
        path = tmp_path / f"{route}-{shot}"
        run.main([shot, route, "blender", str(path)])
        return path

    return create


def test_full_replay_on_independent_saves(simulate, tmp_path, monkeypatch):
    for shot in run.SHOTS:
        for route in run.ROUTES:
            simulate(shot, route)
    checked = Mock(wraps=window_run.checked)
    monkeypatch.setattr(window_run, "checked", checked)
    out = tmp_path / "summary.json"
    record.main([str(tmp_path), str(out)])
    result = read(out)
    assert checked.call_count == 8 and not result["delivery_qualified"]
    for name in ("original", "edit"):
        shot = result["shots"][name]
        assert len(shot["identity"]["poses"]) == 96
        rows = shot["arms"]
        assert [row["route"] for row in rows] == ["native", "fixed", "moving", "interval"]
        assert len({row["parent"] for row in rows}) == len({row["project"] for row in rows}) == 4
        for row in rows[1:]:
            assert row["quality"]["frames"] == 96 and row["quality"]["passed"]
            assert row["pixel_identical_frames"] == list(range(1, 97))
    with pytest.raises(FileExistsError):
        simulate()


@pytest.mark.parametrize(
    "change", ["parent", "stage", "measured", "movie", "receipt", "clock", "solve"]
)
def test_stale_inputs(simulate, change):
    root = simulate()
    relative = {
        "parent": "design/original.blend",
        "stage": "stage/interval.blend",
        "measured": "design/original-report.measured.json",
        "movie": "movie/movie.mp4",
        "receipt": "delivery.json",
        "clock": "clock.json",
        "solve": "design/original.json",
    }
    path = root / relative[change]
    if change == "clock":
        path.write_text(json.dumps(dict(read(path), wall_s=49)))
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        record.inspect(root, "original", "native")


@pytest.mark.parametrize("change", ["audit", "device", "pose", "bounds", "rgb"])
def test_mismatched_pair(simulate, monkeypatch, tmp_path, change):
    simulate()
    simulate(route="fixed")
    if change == "audit":
        monkeypatch.setattr(rapidbuild, "build", partial(fake_build, lens=50))
    if change == "rgb":

        def decode(path, sink):
            for frame in range(1, 97):
                if frame == 96 and path.parent.parent.name == "moving-original":
                    yield pixels(1)
                else:
                    yield pixels(frame)

        monkeypatch.setattr(window_record.stream_record, "decode", decode)
    monkeypatch.setattr(window_run, "render", partial(fake_render, change=change))
    simulate(route="moving")
    with pytest.raises(ValueError, match="Mismatched|Different projected|Changed decoded"):
        record.compare_shot(tmp_path, "original", ("native", "fixed", "moving"))


def test_lossless_candidate_can_still_fail_quality(simulate, monkeypatch, tmp_path):
    simulate()
    monkeypatch.setattr(window_run, "render", partial(fake_render, change="defect"))
    candidate = simulate(route="interval")

    def decode(path, sink):
        for f in range(1, 97):
            yield pixels(250 if path.parent.parent == candidate and f == 48 else f)

    monkeypatch.setattr(window_record.stream_record, "decode", decode)
    pair = record.compare_shot(tmp_path, "original", ("native", "interval"))
    row = pair["arms"][1]
    assert row["max_rgb_code_error"] == 202
    assert not row["quality"]["passed"]
    assert "max_temporal_mae" in row["quality"]["defects"]


def test_recheck_trajectory_and_nested_clocks(simulate):
    root = simulate()
    movie, row, _ = record.inspect(root, "original", "native")
    movie["writes"][43]["pose"]["key"][3] += 0.1
    with pytest.raises(ValueError, match="pose"):
        record.check_poses(read(root / "design/original.json"), movie["writes"])
    build = {"timing": row["forge"]}
    for mapping, field, bad in (
        (row, "build_s", 4),
        (row, "stage_s", 5),
        (row, "render_archive_s", 5),
        (row["clock"], "cpu_s", float("nan")),
        (row["clock"], "peak_rss_bytes", 0),
        (row["clock"], "swap_before", None),
        (row["forge"], "extract_s", 0.1),
        (row["forge"], "audit_s", 4),
        (row["stage"]["worker"], "wall_s", 7),
        (movie["worker"], "cpu_s", False),
        (movie["writes"][0], "finish_s", 5),
    ):
        saved = mapping[field]
        mapping[field] = bad
        with pytest.raises(ValueError):
            record.check_clock(row["clock"], row, build, row["stage"], movie)
        mapping[field] = saved


@pytest.mark.parametrize(
    "routes", [("native",), ("moving", "fixed"), ("native", "fixed", "fixed"), ("native", "tight")]
)
def test_no_unmatched_scoring(tmp_path, routes):
    with pytest.raises(ValueError):
        record.study(tmp_path, routes)
