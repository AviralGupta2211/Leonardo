"""End-to-end worker protocol using tiny synthetic stills and no external processes."""

import hashlib
from contextlib import nullcontext, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from PIL import Image

from experiments import window_cycles as worker
from experiments import window_film, window_plan
from experiments import window_run as run


def _stage(root):
    root.mkdir()
    project = root / "interval.blend"
    project.write_bytes(b"new development project")
    job = {"mode": "build", "project": "a" * 64, "scene_sha256": "b" * 64, "shot": "original"}
    build = {"job": job, "derived": run.digest(project)}
    run.write(root / "job.json", {**job, "dest": str(root)})
    run.write(root / "worker.json", build)
    run.write(
        root / "result.json",
        {
            **build,
            "worker_sha256": run.digest(root / "worker.json"),
            "job_sha256": run.digest(root / "job.json"),
            "worker": {"wall_s": 1},
            "wall_s": 2,
        },
    )
    return project


def _scene(project):
    r = NS(
        engine="CYCLES",
        use_border=False,
        film_transparent=False,
        resolution_percentage=100,
        fps=24,
        fps_base=1,
        image_settings=NS(),
    )
    scene = NS(
        name=worker.interval_stage.STAGE,
        get={"interval_source": "a" * 64, "leo_source_hash": "b" * 64}.get,
        world=NS(color=worker.interval_stage.SKY, use_nodes=False),
        view_settings=NS(view_transform="AgX", look=run.LOOK),
        camera=NS(name="Track", data=NS(type="PERSP", lens=59, sensor_width=36)),
        frame_start=1,
        frame_end=96,
        frame_step=1,
        render=r,
        cycles=NS(
            **run.BOUNCES,
            sampling_pattern="AUTOMATIC",
            denoising_prefilter="ACCURATE",
            denoising_quality="HIGH",
            denoising_input_passes="RGB_ALBEDO_NORMAL",
        ),
        objects=[NS(type="MESH")],
        frame_set=lambda f: setattr(scene, "frame", f),
    )
    prefs = NS(refresh_devices=lambda: None, devices=[NS(type="METAL", name="unit test")])
    ctx = NS(
        scene=scene,
        preferences=NS(addons={"cycles": NS(preferences=prefs)}),
        evaluated_depsgraph_get=lambda: None,
        view_layer=NS(cycles=NS(use_denoising=True)),
    )
    return NS(
        context=ctx, data=NS(filepath=str(project)), app=NS(version=(4, 5), version_string="4.5")
    )


def _box(f, size):
    x = int((size[0] - 60) * f / 96) + 20
    y = size[1] // 2 - 8
    return x, y, x + 18, y + 16


@pytest.fixture
def studio(tmp_path, monkeypatch):
    project = _stage(tmp_path / "stage")
    instance = NS(project=project, projected=[], rendered=[], corrupt=False, wrong_order=False)

    def support(scene, graph, size):
        instance.projected.append(scene.frame)
        return _box(scene.frame, size)

    def state(s):
        return {"eye": [0, 0, s.frame], "key": [1, 1, 1, 130 + s.frame], "angle": s.frame * 0.1}

    def spawn(command, **kwargs):
        request = run.read(Path(command[-1]))
        bpy = _scene(project)
        scene = bpy.context.scene

        def draw(*, write_still):
            assert write_still and scene.cycles.use_denoising and scene.cycles.denoising_use_gpu
            assert scene.render.use_persistent_data
            r = scene.render
            w, h = request["size"]
            if r.use_border:
                assert r.use_crop_to_border
                rect = (
                    int(r.border_min_x * w),
                    h - int(r.border_max_y * h),
                    int(r.border_max_x * w),
                    h - int(r.border_min_y * h),
                )
            else:
                rect = (0, 0, w, h)
            instance.rendered.append(scene.frame)
            image = Image.new("RGB", window_plan.dimensions(rect), window_film.SKY)
            x, y, _, _ = _box(scene.frame, (w, h))
            image.putpixel((x - rect[0], y - rect[1]), (200, 10, scene.frame))
            if instance.corrupt:
                image.putpixel((image.width // 2, 4), (0, 1, 2))
            image.save(r.filepath)
            return {"FINISHED"}

        bpy.ops = NS(render=NS(render=draw))
        log = StringIO()
        with redirect_stdout(log):
            worker.render(bpy, request)
        output = log.getvalue().encode()
        if instance.wrong_order:
            output = output.replace(worker.READY + b"1\n", worker.READY + b"2\n", 1)
        instance.child = NS(stdout=BytesIO(output), pid=4, returncode=None, kill=Mock())
        return nullcontext(instance.child)

    monkeypatch.setattr(worker.interval_stage, "support", support)
    monkeypatch.setattr(worker.interval_stage, "state", state)
    monkeypatch.setattr(run.subprocess, "Popen", spawn)
    usage = NS(ru_utime=0.1, ru_stime=0.2, ru_maxrss=42)
    monkeypatch.setattr(run.os, "wait4", lambda pid, flags: (pid, 0, usage))
    monkeypatch.setattr(run.stream_sink, "encode", lambda *a, **kw: pytest.fail("unexpected movie"))
    return instance


@pytest.mark.parametrize("mode", window_plan.MODES)
@pytest.mark.parametrize("transport", ["png", "tga"])
def test_pilot_matches_source_and_plans_every_pose(studio, mode, transport):
    dest = studio.project.parent.parent / "out"
    run.main([str(studio.project), str(dest), mode, "--height", "360", "--transport", transport])
    data = run.checked(studio.project, dest)
    assert data["sink"] is None and not (dest / "movie.mp4").exists()
    assert studio.rendered == list(window_plan.PILOT)
    assert studio.projected == ([] if mode == "native" else list(window_plan.FRAMES))
    assert data["unique_rgb"] == 3 and len(data["writes"]) == 3
    if mode in ("fixed", "moving", "native"):
        assert data["size_runs"] == 1
    for row in data["writes"]:
        f = row["frame"]
        path = dest / f"frame_{f:04d}.png"
        with Image.open(path) as im:
            assert im.size == (640, 360)
            assert im.getpixel(_box(f, im.size)[:2]) == (200, 10, f)
            assert hashlib.sha256(im.tobytes()).hexdigest() == row["rgb_sha256"]
            assert run.digest(path) == row["sha256"]
    assert not list(dest.glob(".window-*"))
    with pytest.raises(FileExistsError):
        run.main([str(studio.project.parent), str(dest), mode])


def test_ordered_movie_and_validation(studio, monkeypatch):
    def encode(source, movie, size, validate):
        begin = run.perf_counter()
        assert size == (160, 90)
        hashes = []
        for index, pixels in enumerate(source, 1):
            im = Image.frombytes("RGB", size, pixels)
            assert im.getpixel(_box(index, size)[:2]) == (200, 10, index)
            hashes.append(hashlib.sha256(pixels).hexdigest())
        assert len(hashes) == len(set(hashes)) == 96
        validate()
        movie.write_bytes(b"synthetic movie stub")
        return {
            "decoded_rgb_sha256": hashes,
            "rgb_sha256": hashes,
            "movie_sha256": run.digest(movie),
            "movie_bytes": movie.stat().st_size,
            "encode_s": run.perf_counter() - begin,
            "verify_s": 1e-10,
            "wall_s": run.perf_counter() - begin,
        }

    monkeypatch.setattr(run.stream_sink, "encode", encode)
    dest = studio.project.parent.parent / "stream"
    args = run.parser().parse_args(
        [str(studio.project.parent), str(dest), "moving", "--frames", "full"]
    )
    args.height = 90  # The sink is simulated. Keep the entire test under five MB of pixel data.
    data = run.render(args)
    assert not list(dest.glob("*.png"))
    assert data["unique_rgb"] == 96 and data["fraction"] == data["planned_fraction"]
    assert all(r["duplicate_of"] is None and r["sha256"] is None for r in data["writes"])
    monkeypatch.setattr(
        run.stream_sink, "_verify", lambda *a: {"decoded_rgb_sha256": data["sink"]["rgb_sha256"]}
    )
    assert run.checked(studio.project, dest, redecode=True) == data
    receipt = dest / "result.json"
    original = receipt.read_bytes()
    for arm in ("verify", "assembly"):
        bad = run.read(receipt)
        if arm == "verify":
            bad["sink"]["verify_s"] = data["wall_s"]
        else:
            for row in bad["writes"]:
                row["finish_s"] = data["wall_s"] / 2
        receipt.write_text(run.json.dumps(bad))
        with pytest.raises(ValueError, match="durations"):
            run.checked(studio.project, dest, redecode=True)
        receipt.write_bytes(original)
    monkeypatch.setattr(run.stream_sink, "_verify", lambda *a: {"decoded_rgb_sha256": []})
    with pytest.raises(ValueError, match="Changed movie verification"):
        run.checked(studio.project, dest, redecode=True)
    (dest / "movie.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError, match="movie receipt"):
        run.checked(studio.project, dest)


@pytest.mark.parametrize("name", ["plan.json", "job.json", "worker.json", "frame_0048.png"])
def test_pilot_receipt_tampering(studio, name):
    dest = studio.project.parent.parent / "pilot"
    run.main([str(studio.project), str(dest), "moving", "--height", "360"])
    if name.endswith(".png"):
        (dest / name).write_bytes((dest / "frame_0001.png").read_bytes())
    else:
        (dest / name).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Changed"):
        run.checked(studio.project, dest)


def test_guard_and_motion_receipt_replay(studio):
    dest = studio.project.parent.parent / "pilot"
    run.main([str(studio.project), str(dest), "moving", "--height", "360"])
    path = dest / "result.json"
    data = run.read(path)
    first = data["writes"][0]
    first["guard"].clear()
    path.write_text(run.json.dumps(data))
    with pytest.raises(ValueError, match="guard"):
        run.checked(studio.project, dest)
    first["pose"]["angle"] += 1
    path.write_text(run.json.dumps(data))
    with pytest.raises(ValueError, match="Changed exposure"):
        run.checked(studio.project, dest)


@pytest.mark.parametrize("bad", ["corrupt", "wrong_order"])
def test_abort_without_a_receipt(studio, bad):
    setattr(studio, bad, True)
    dest = studio.project.parent.parent / "bad"
    with pytest.raises(ValueError, match="guard|announcement"):
        run.main([str(studio.project), str(dest), "moving", "--height", "360"])
    studio.child.kill.assert_called_once()
    assert not (dest / "result.json").exists()
    assert not list(dest.glob(".window-*"))


def test_broken_encoder_closes_renderer(studio, monkeypatch):
    def broken(source, *a, **kw):
        next(source)
        raise BrokenPipeError("stop")

    monkeypatch.setattr(run.stream_sink, "encode", broken)
    dest = studio.project.parent.parent / "broken"
    args = run.parser().parse_args([str(studio.project), str(dest), "moving", "--frames", "full"])
    args.height = 90
    with pytest.raises(BrokenPipeError):
        run.render(args)
    studio.child.kill.assert_called_once()
    assert not list(dest.glob(".window-*"))
    assert not (dest / "movie.mp4").exists()


def test_stale_project_blocks_before_render(studio):
    studio.project.write_bytes(b"changed after build")
    dest = studio.project.parent.parent / "bad"
    with pytest.raises(ValueError, match="Changed Interval"):
        run.main([str(studio.project), str(dest), "native"])
    assert not dest.exists()
