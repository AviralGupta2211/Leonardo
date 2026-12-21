"""In-process simulated worker, including receipts and decoded RGB checks."""

import json
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from experiments import alloy_cycles, interval_record
from experiments import interval_run as run


def _worker(cmd, *streams):
    job_path = Path(cmd[-1])
    job = json.loads(job_path.read_bytes())
    root, mode = Path(job.pop("dest")), job["mode"]
    if mode == "build":
        project = root / "interval.blend"
        project.write_bytes(b"finite stage")
        result = {"job": job, "derived": run.digest(project), "blender": "fake"}
    else:
        native = mode == "native"
        settings = {
            "blender": "fake",
            "devices": ["mock"],
            "device": "GPU",
            "compute_device_type": "METAL",
            "samples": job["samples"],
            "seed": job["seed"],
            "use_animated_seed": False,
            "use_adaptive_sampling": bool(job["adaptive"]),
            "threshold": job["adaptive"],
            "denoise": native,
            "denoiser": "OPENIMAGEDENOISE",
            "denoising_use_gpu": True,
            "auxiliary": not native,
            "pixel_filter_type": "BOX",
            "sampling_pattern": "mock",
            "dither_intensity": 0,
            "use_persistent_data": True,
            "bounces": alloy_cycles.BOUNCES,
            "view": "AgX",
            "look": alloy_cycles.LOOK,
            "camera": "Track",
        }
        sky = {k: "00" * 12 for k in run.interval_film.PASSES}
        bounds = [(f, 25, f + 80, 90) for f in job["frames"]]
        rects = run.interval_plan.plan(mode, job["size"], bounds, job["penalty"])
        rows = []
        for f, rect, bound in zip(job["frames"], rects, bounds, strict=True):
            image = Image.new("RGB", tuple(job["size"]), (0, 0, f))
            image.save(root / f"frame_{f:04d}.png", compress_level=1 if mode == "full" else 3)
            row = {
                "frame": f,
                "rect": rect,
                "bound": bound,
                "seconds": 0.00001,
                "render_write_s": 0.000001,
                "pose": {"eye": [1, f, 1], "key": [f, 0, 1, f + 100], "angle": 0.01 * f},
            }
            if not native:
                row["linear"] = {k: "ab" * 32 for k in sky}
                row["filtered"] = "ff" * 32
            rows.append(row)
        result = {"job": job, "writes": rows, "settings": settings, "plan_s": 0.00001, "sky": sky}
    run.write(root / "worker.json", result)
    return {"wall_s": 0.0001, "cpu_s": 0, "peak_rss_bytes": 0}


@pytest.fixture
def arms(tmp_path, monkeypatch):
    # Building and rendering both pass through this mock. No process starts.
    monkeypatch.setattr(run.paper_series, "_timed", _worker)
    (tmp_path / "edit.blend").write_bytes(b"initial project")
    fake = {
        "project": run.digest(tmp_path / "edit.blend"),
        "shot": "edit",
        "scene_sha256": "d" * 64,
    }
    monkeypatch.setattr(run.alloy_control, "inputs", lambda *_: fake)
    library = tmp_path / "fake-oidn"
    library.write_bytes(b"placeholder")
    build = str(tmp_path / "stage")
    run.main(["build", str(tmp_path), "edit", build])
    for mode in ("full", "interval", "native"):
        run.main(
            [
                "render",
                build,
                str(tmp_path / mode),
                mode,
                "--oidn",
                str(library),
                "--frames",
                "1,48,96",
            ]
        )
    return tmp_path


def test_check_excludes_impossible_worker_timing(arms):
    path = arms / "full" / "result.json"
    data = run._load(path)
    data["worker"]["wall_s"] = 0.000035
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="durations"):
        run.checked(path.parent)


def test_reject_copied_repeat_even_with_new_job(arms):
    full = run.checked(arms / "full")
    with pytest.raises(ValueError, match="Reused receipt"):
        interval_record.independent({"full": full, "repeat": {**full, "job_sha256": "af" * 32}})


def test_replay_and_no_duplicate_credit(arms):
    ref, test = run.checked(arms / "full"), run.checked(arms / "interval")
    report = run.compare(ref, test)
    assert report["matched_linear_and_rgb"] and not report["distinct_96"]
    assert report["fraction"] < 1 and report["size_runs"] == 1
    assert run.compare(ref, run.checked(arms / "native"))["matched_linear_and_rgb"] is None
    folder = arms / "interval"
    (folder / "frame_0096.png").write_bytes((folder / "frame_0001.png").read_bytes())
    replay = run.verify(folder, run._load(folder / "worker.json"))
    assert replay["unique_rgb"] == 2 and replay["writes"][2]["duplicate_of"] == 1
    with pytest.raises(ValueError, match="Changed pixels"):
        run.checked(folder)


def test_mismatch_rejects_both_underlying_and_visible_errors(arms):
    ref, test = run.checked(arms / "full"), run.checked(arms / "interval")
    row = test["writes"][0]
    row["linear"]["Denoising Normal"] = "ef" * 32
    row["rgb_sha256"] = "00" * 32
    report = run.compare(ref, test)
    assert not report["matched_linear_and_rgb"]
    assert report["different"]["Denoising Normal"] == report["different"]["rgb"] == [1]
    for key in ("seed", "project", "adaptive", "oidn_sha256"):
        altered = deepcopy(test)
        altered["job"][key] = "other"
        with pytest.raises(ValueError, match="Unmatched"):
            run.compare(ref, altered)
    with pytest.raises(ValueError, match="Different poses"):
        row["pose"]["angle"] += 0.1
        run.compare(ref, test)


def test_native_is_a_separate_control(arms):
    ref, test = run.checked(arms / "full"), run.checked(arms / "interval")
    native = run.checked(arms / "native")
    assert run.compare_set(ref, [test])[0]["native_rgb_match"] is None
    assert run.compare_set(ref, [test, native])[0]["native_rgb_match"]
    repeat = deepcopy(native)
    repeat["writes"][1]["rgb_sha256"] = "33" * 32
    report = run.compare_set(ref, [test, native, repeat])[0]
    assert report["matched_linear_and_rgb"] and not report["native_rgb_match"]
    assert report["native_rgb_different"] == [48]


def test_tampered_job_static_camera_and_bad_window(arms):
    folder = arms / "interval"
    data = run._load(folder / "worker.json")
    rows = data["writes"]
    rows[0]["pose"]["eye"] = rows[1]["pose"]["eye"]
    with pytest.raises(ValueError, match="Static eye"):
        run.verify(folder, data)
    rows[0]["rect"][1] += 1
    with pytest.raises(ValueError, match="Window"):
        run.verify(folder, data)
    (folder / "worker.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Changed worker"):
        run.checked(folder)


def test_reject_changed_source_before_launch(arms):
    path = arms / "stage"
    (path / "interval.blend").write_bytes(b"modified")
    with pytest.raises(ValueError, match="unchanged"):
        run.main(["render", str(path), str(arms / "new"), "full"])
    assert not (arms / "new").exists()


def test_blender_boundary_restores_all_three_inputs_before_filter(tmp_path, monkeypatch):
    """Exercise the worker loop without calling Blender, OIDN or any executable."""
    stage = run.interval_stage
    lib = tmp_path / "test-library"
    lib.write_bytes(b"stand-in")
    size = [10, 8]
    rects = {1: (1, 1, 6, 6), 2: (4, 2, 9, 7)}
    render = NS(image_settings=NS(), resolution_x=10, resolution_y=8)
    scene = NS(
        name=stage.STAGE,
        get=lambda key: "original",
        render=render,
        cycles=NS(sampling_pattern="test", use_adaptive_sampling=False),
    )
    scene.frame_set = lambda f: setattr(scene, "frame", f)
    ctx = NS(
        scene=scene,
        view_layer=NS(name="L", cycles=NS()),
        evaluated_depsgraph_get=lambda: None,
    )
    images = NS(new=lambda *a, **kw: None, remove=lambda _: None)
    observed = []

    def trace(*, write_still):
        assert write_still and render.use_border and render.use_crop_to_border
        assert render.image_settings.file_format == "OPEN_EXR_MULTILAYER"
        assert not scene.cycles.use_denoising and ctx.view_layer.cycles.denoising_store_passes
        Path(render.filepath).write_bytes(b"stand-in")
        return {"FINISHED"}

    def read(path, dims, layer):
        assert path.exists() and dims == (5, 5) and layer == "L"
        sample = run.interval_film.PIXEL.pack(1, 2, scene.frame)
        return {k: bytes(12 * 12) + sample + bytes(12 * 12) for k in run.interval_film.PASSES}

    def denoise(*inputs):
        assert len(inputs) == 3
        x, y, _, _ = rects[scene.frame]
        offset = 12 * ((y + 2) * size[0] + x + 2)
        expected = bytearray(12 * 80)
        expected[offset : offset + 12] = run.interval_film.PIXEL.pack(1, 2, scene.frame)
        assert all(data == expected for data in inputs)
        observed.append(scene.frame)
        return inputs[0]

    def save(image, scene, data, path):
        assert render.image_settings.file_format == "PNG"
        Image.new("RGB", tuple(size), (scene.frame, 0, 0)).save(path)

    def mock_filter(path, w, h, *, guides):
        assert path == lib and [w, h] == size and guides
        return nullcontext(NS(filter=denoise))

    monkeypatch.setattr(stage.alloy_cycles, "configure", lambda *_: {})
    monkeypatch.setattr(stage, "support", lambda *_: rects[scene.frame])
    monkeypatch.setattr(stage, "state", lambda *_: {})
    monkeypatch.setattr(stage, "Denoiser", mock_filter)
    monkeypatch.setattr(stage.interval_film, "read_passes", read)
    monkeypatch.setattr(stage.interval_film, "save_display", save)
    bpy = NS(context=ctx, data=NS(images=images), ops=NS(render=NS(render=trace)))
    job = {
        "parent": "original",
        "size": size,
        "mode": "interval",
        "frames": [1, 2],
        "penalty": 3,
        "oidn": str(lib),
        "oidn_sha256": run.digest(lib),
    }
    report = stage.render(bpy, job, tmp_path)
    assert observed == [1, 2]
    assert [r["rect"] for r in report["writes"]] == list(rects.values())
    assert len(list(tmp_path.glob("*.png"))) == 2
