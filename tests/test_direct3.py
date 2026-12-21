"""Direct3 receipt replay with synthetic projects and tiny in-memory RGB frames."""

import hashlib
import json

import pytest

from experiments import alloy_cycles, direct3_run, dispatch_run, window_plan
from experiments import direct3_record as record
from experiments.alloy_cycles import digest, write
from experiments.lathe_record import read

SIZE = (16, 16)


def pixels(frame):
    return bytes([frame]) * (3 * SIZE[0] * SIZE[1])


def settings():
    return {
        "blender": "4.5.18 LTS",
        "devices": ["test"],
        "device": "GPU",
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
        "bounces": alloy_cycles.BOUNCES,
        "view": "AgX",
        "look": alloy_cycles.LOOK,
        "camera": "Track",
        "format": "TARGA_RAW",
        "color_mode": "RGB",
        "color_depth": "8",
        "use_border": False,
        "sampling_pattern": "AUTOMATIC",
        "meshes": 2,
        "threshold": 0.05,
        "preset": "hero",
        "size": [1920, 1080],
        "resolution_percentage": 100,
        "fps": 24,
        "fps_base": 1.0,
    }


def exposures(plan):
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    driver = plan["wheels"][0]
    for frame in record.FRAMES:
        t = (frame - 1) / 95
        eye, _, key, power = record.forge_stage.motion(t, width, "hero")
        pose = {
            "eye": list(eye),
            "key": [*key, power],
            "angle": driver["phase"] + driver["omega"] * t,
        }
        yield {"frame": frame, "rect": [0, 0, 1920, 1080], "seconds": 0.05, "pose": pose}


def build(root, shot, route):
    design = root / "design"
    design.mkdir(parents=True)
    request, payload = dispatch_run.plan(shot)
    source = design / f"{shot}.json"
    source.write_bytes(payload)
    project = source.with_suffix(".blend")
    project.write_bytes((route + shot).encode())
    plan = record.forge_design.read_plan(payload)
    report = design / f"{shot}-report.json"
    measured = report.with_suffix(".measured.json")
    write(measured, plan)
    write(
        report,
        {
            "passed": True,
            "failures": [],
            "frames_checked": 96,
            "blender": [4, 5, 18],
            "plan_sha256": digest(source),
            "blend_sha256": digest(project),
            "measured_sha256": digest(measured),
        },
    )
    receipt = record.rapidbuild._verify(source, report, payload, plan, digest(project), {})
    timing = {
        "stage_s": 1,
        "audit_s": 1,
        "inspect_s": 0.1,
        "certify_s": 0.1,
        "extract_s": 0.0,
        "wall_s": 2.5,
    }
    receipt.update(preset="hero", triangles=None, timing=timing)
    write(design / f"{shot}-receipt.json", receipt)
    return request, plan, digest(project), timing


def delivery(root, shot, route, frames):
    request, plan, project, timing = build(root, shot, route)
    dest = root / "movie"
    dest.mkdir()
    archive = dest / "movie.mp4"
    archive.write_bytes((shot + route).encode())
    hashes = [hashlib.sha256(p).hexdigest() for p in frames]
    sink = {
        "rgb_sha256": hashes,
        "decoded_rgb_sha256": hashes,
        "movie_sha256": digest(archive),
        "movie_bytes": archive.stat().st_size,
        "wall_s": 10,
        "encode_s": 8,
        "verify_s": 1,
    }
    worker = {"wall_s": 7, "cpu_s": 3, "peak_rss_bytes": 90}
    movie = {"sink": sink, "wall_s": 11, "prep_s": 0.2}
    data = {
        "shot": shot,
        "route": route,
        "project": project,
        "request": request,
        "movie": digest(archive),
        "build_s": 3,
        "render_archive_s": 12,
    }
    if route == "cycles8":
        folder = dest / "frames"
        folder.mkdir()
        write(folder / "job.json", {"project": project})
        write(folder / "worker.json", {"shot": shot})
        movie.update(shot=shot, project=project, worker=dict(worker=worker, **settings()))
    else:
        job = direct3_run.make_job(root / "design", shot)
        write(dest / "job.json", dict(job, dest=str(dest), scratch=str(dest / ".direct3-test")))
        write(dest / "plan.json", window_plan.schedule(job, None))
        writes = list(exposures(plan))
        report = {
            "job": job,
            "settings": settings(),
            "writes": writes,
            "plan_s": 0.01,
            "plan_sha256": digest(dest / "plan.json"),
        }
        write(dest / "worker.json", report)
        movie.update(report)
        movie.update(
            worker=worker,
            worker_sha256=digest(dest / "worker.json"),
            job_sha256=digest(dest / "job.json"),
            fraction=1.0,
            planned_fraction=1.0,
            unique_rgb=96,
            size_runs=1,
            rect_runs=1,
            children_cpu_s=4,
            driver_cpu_s=1,
            writes=[
                dict(
                    row,
                    rgb_sha256=sha,
                    guard={},
                    duplicate_of=None,
                    sha256=None,
                    read_s=0.01,
                    finish_s=0.02,
                )
                for row, sha in zip(writes, hashes, strict=True)
            ],
        )
        data.update(
            parent=project, kernels=direct3_run.recipe(), solve_s=0.1, readback_s=0.2, stage_s=0.0
        )
    write(dest / "result.json", movie)
    data.update(direct3_run.bindings(root, shot))
    write(root / "delivery.json", data)
    clock = {
        "wall_s": 20 if route == "cycles8" else 16,
        "cpu_s": 6,
        "peak_rss_bytes": 100,
        "driver_peak_rss_native": 10,
        "swap_before": None,
        "swap_after": None,
        "receipt": digest(root / "delivery.json"),
    }
    write(root / "clock.json", clock)
    return dict(data, clock=clock, rgb_sha256=hashes, components=timing)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(record.rapidbuild.forge, "inspect", lambda _: {"passed": True})
    monkeypatch.setattr(record.rapidbuild.forge, "certify", lambda _: {"passed": True})
    monkeypatch.setattr(record.dispatch_record, "check_renderer", lambda *args: None)
    monkeypatch.setattr(record.window_record, "SIZE", SIZE)
    monkeypatch.setattr(record, "SIZE", SIZE)
    decoded = {}
    monkeypatch.setattr(
        record.window_record.stream_record, "decode", lambda path, _: iter(decoded[path])
    )
    fresh, root = tmp_path / "fresh", tmp_path / "direct3"
    pins = {}
    for route, base in (("cycles8", fresh), ("direct3", root)):
        folder = base / f"{route}-original"
        frames = [pixels(i) for i in record.FRAMES]
        if route == "direct3":
            frames[47] = pixels(255)
        decoded[folder / "movie/movie.mp4"] = frames
        pins[route] = delivery(folder, "original", route, frames)
    return fresh, root, pins["cycles8"], decoded


def test_published_controls():
    controls = record.controls()
    assert set(controls) == {"original", "edit"}
    for shot, row in controls.items():
        assert row["request"] == dispatch_run.plan(shot)[0]
        assert row["route"] == "cycles8"
        assert len(set(row["rgb_sha256"])) == 96


def test_offline_failure_kept_and_clocks_paired(pair, tmp_path, monkeypatch):
    fresh, root, pin, decoded = pair
    pins = {"original": pin}
    for route, base in (("cycles8", fresh), ("direct3", root)):
        folder = base / f"{route}-edit"
        frames = [pixels(i) for i in record.FRAMES]
        decoded[folder / "movie/movie.mp4"] = frames
        row = delivery(folder, "edit", route, frames)
        if route == "cycles8":
            pins["edit"] = row
    monkeypatch.setattr(record, "controls", lambda: pins)
    out = tmp_path / "scores.json"
    args = list(map(str, (fresh, root, out)))
    assert record.main(args) == 1
    study = read(out)
    assert not study["delivery_qualified"]
    assert study["shots"]["edit"]["quality"]["passed"]
    assert study["shots"]["edit"]["pixel_identical_frames"] == record.FRAMES
    result = study["shots"]["original"]
    assert result["speedup"] == 20 / 16
    assert result["saved_s"] == 4
    assert result["quality"]["thresholds"] == record.take_metrics._LIMITS
    assert result["quality"]["failed_local_frames"] == 1
    assert result["quality"]["min_block_frame"] == 48
    assert "max_temporal_mae" in result["quality"]["defects"]
    assert len(result["pixel_identical_frames"]) == 95
    assert result["max_rgb_code_error"] == 207
    with pytest.raises(FileExistsError):
        record.main(args)


@pytest.mark.parametrize("route", ["cycles8", "direct3"])
def test_changed_decoded_rgb(pair, route):
    fresh, root, pin, decoded = pair
    folder = (fresh if route == "cycles8" else root) / f"{route}-original"
    decoded[folder / "movie/movie.mp4"][95] = pixels(0)
    with pytest.raises(ValueError, match="decoded"):
        record.compare(fresh, root, "original", pin)


def test_swapped_control_clock(pair):
    fresh, root, pin, _ = pair
    pin["clock"]["wall_s"] = 99
    with pytest.raises(ValueError, match="clock"):
        record.compare(fresh, root, "original", pin)


@pytest.mark.parametrize("field", ["eye", "key", "angle"])
def test_wrong_hero_pose(field):
    plan = record.forge_design.read_plan(dispatch_run.plan("edit")[1])
    rows = list(exposures(plan))
    record.check_poses(plan, rows)
    rows[60]["pose"][field] = rows[20]["pose"][field]
    with pytest.raises(ValueError, match="frame 61"):
        record.check_poses(plan, rows)


@pytest.mark.parametrize("change", ["job", "worker", "plan", "movie", "project", "clock"])
def test_replacement_during_scoring(pair, monkeypatch, change):
    fresh, root, pin, _ = pair
    arm = root / "direct3-original"
    path = {
        "movie": "movie/movie.mp4",
        "project": "design/original.blend",
        "clock": "clock.json",
    }.get(change, f"movie/{change}.json")

    def replace(*_):
        (arm / path).write_bytes(b"{}")
        return {}

    monkeypatch.setattr(record, "score", replace)
    with pytest.raises(ValueError):
        record.compare(fresh, root, "original", pin)


@pytest.mark.parametrize(
    "field,value", [("wall_s", 15), ("cpu_s", 4.9), ("peak_rss_bytes", 89), ("swap_before", "x")]
)
def test_parent_bounds(pair, field, value):
    _, root, _, _ = pair
    arm = root / "direct3-original"
    clock = read(arm / "clock.json")
    clock[field] = value
    with pytest.raises(ValueError):
        record.check_clock(
            clock,
            read(arm / "delivery.json"),
            read(arm / "design/original-receipt.json"),
            read(arm / "movie/result.json"),
        )


@pytest.mark.parametrize(
    "change", ["samples", "format", "device", "crop", "duplicate", "hash", "pose"]
)
def test_reject_substituted_take(pair, change):
    _, root, _, _ = pair
    arm = root / "direct3-original"
    movie = read(arm / "movie/result.json")
    baseline = settings()
    plan = read(arm / "design/original.json")
    row = movie["writes"][12]
    if change == "samples":
        movie["job"]["samples"] = 4
    elif change == "format":
        movie["settings"]["format"] = "PNG"
    elif change == "device":
        baseline["devices"] = ["other"]
    elif change == "crop":
        row["rect"][0] = 1
    elif change == "duplicate":
        row["duplicate_of"] = 1
    elif change == "hash":
        row["rgb_sha256"] = "0" * 64
    else:
        row["pose"]["angle"] += 0.01
    with pytest.raises(ValueError):
        record.check_take(arm, "original", movie, plan, baseline)


def test_changed_measured_train(pair):
    _, root, _, _ = pair
    arm = root / "direct3-original"
    measured = arm / "design/original-report.measured.json"
    train = read(measured)
    train["wheels"][0]["profile"][0][0] += 0.01
    measured.write_text(json.dumps(train))
    with pytest.raises(ValueError, match="tooth profile"):
        record.check_build(
            arm, "original", dispatch_run.plan("original")[1], read(arm / "delivery.json"), False
        )


def test_pinned_replication(tmp_path):
    path = tmp_path / "replication.json"
    rows = list(record.controls().values())
    write(path, {"results": rows})
    assert record.controls(path, digest(path)) == record.controls()
    with pytest.raises(ValueError, match="Changed Dispatch"):
        record.controls(path, "a" * 64)
    extra = tmp_path / "duplicate.json"
    write(extra, {"results": rows + rows})
    with pytest.raises(ValueError, match="exactly one"):
        record.controls(extra, digest(extra))


def test_asymmetric_rgb_peak(monkeypatch):
    from PIL import Image

    monkeypatch.setattr(record, "SIZE", (32, 32))

    def seq(red):
        for i in record.FRAMES:
            color = (red if i == 48 else 23, 171, 56)
            yield {"frame": i, "rgb_sha256": str(color)}, Image.new("RGB", (32, 32), color)

    result = record.score(seq(23), seq(30))
    assert result["max_rgb_code_error"] == 7
    assert 48 not in result["pixel_identical_frames"]
    assert len(result["pixel_identical_frames"]) == 95
