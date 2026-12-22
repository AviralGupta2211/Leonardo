"""CPU-only animation event, clock and delivery checks."""

import sys
from io import BytesIO
from types import SimpleNamespace

import pytest

from experiments import direct3_run, dispatch_control, sustain_cycles, sustain_run
from experiments.lathe_record import read


def rig(frame):
    def obj(what):
        return SimpleNamespace(matrix_world=SimpleNamespace(translation=[frame, what, 3]))

    camera = obj(1)
    camera.name = "Track"
    key = obj(2)
    key.data = SimpleNamespace(energy=frame + 10)
    driver = SimpleNamespace(rotation_euler=SimpleNamespace(z=frame / 10))
    return SimpleNamespace(
        frame_current=frame,
        render=SimpleNamespace(),
        camera=camera,
        objects={"Track": camera, "Key": key, "driver": driver},
    )


def animation(scratch, events, *, graph=True, missing=False, status="FINISHED"):
    handlers = SimpleNamespace(render_write=[], frame_change_post=[])
    scene = rig(1)
    calls = []

    def invoke(**kwargs):
        calls.append(kwargs)
        assert scene.render.filepath == str(scratch / "frame_####")
        assert not scene.render.use_overwrite and not scene.render.use_placeholder
        for frame in events:
            scene.frame_current = frame
            if graph:
                # Keep original scene objects stale to reproduce the real regression.
                deps = SimpleNamespace(mode="RENDER", scene_eval=rig(1), objects=rig(frame).objects)
                handlers.frame_change_post[0](scene, deps)
            if not missing:
                (scratch / f"frame_{frame:04d}.tga").touch()
            handlers.render_write[0](scene, None)
        return {status}

    return SimpleNamespace(
        calls=calls,
        context=SimpleNamespace(scene=scene),
        app=SimpleNamespace(handlers=handlers),
        ops=SimpleNamespace(render=SimpleNamespace(render=invoke)),
    )


def test_single_call_real_pose_and_ready(tmp_path, capsys, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    job = sustain_cycles.direct.native_job({"shot": "edit", "project": "test"})
    bpy = animation(scratch, job["frames"])
    monkeypatch.setattr(sustain_cycles.direct, "configure", lambda *args: {"marker": True})
    sustain_cycles.render(bpy, dict(job, dest=tmp_path, scratch=scratch))
    assert bpy.calls == [{"animation": True}]
    report = read(tmp_path / "worker.json")
    sustain_run.check_animation(dict(report, worker={"wall_s": 10}))
    assert report["settings"] == {"marker": True} and report["job"] == job
    assert all(w["rect"] == [0, 0, 1920, 1080] for w in report["writes"])
    assert [w["pose"]["angle"] for w in report["writes"]] == [i / 10 for i in job["frames"]]
    stream = BytesIO(capsys.readouterr().out.encode())
    assert list(dispatch_control.events(stream, BytesIO(), job["frames"])) == job["frames"]
    assert not bpy.app.handlers.render_write and not bpy.app.handlers.frame_change_post


@pytest.mark.parametrize(
    "events,options",
    [
        ([2], {}),
        ([1, 1], {}),
        ([1], {}),
        ([1, 2], {"missing": True}),
        ([1, 2], {"status": "CANCELLED"}),
    ],
)
def test_callback_failure_is_fatal(tmp_path, events, options):
    bpy = animation(tmp_path, events, **options)
    with pytest.raises(ValueError):
        sustain_cycles.animate(bpy, tmp_path, {"rects": [[], []]}, [1, 2])
    assert not bpy.app.handlers.render_write and not bpy.app.handlers.frame_change_post


def test_refuse_stale_still(tmp_path):
    bpy = animation(tmp_path, [1])
    (tmp_path / "frame_0001.tga").touch()
    with pytest.raises(ValueError, match="empty scratch"):
        sustain_cycles.animate(bpy, tmp_path, {}, [1])
    assert not bpy.calls


@pytest.mark.parametrize(
    "timeout,code", [(5, "raise SystemExit(2)"), (0.07, "import time\ntime.sleep(10)")]
)
def test_failed_child(tmp_path, timeout, code):
    with (tmp_path / "log").open("xb") as log:
        clock = sustain_run.measure([sys.executable, "-c", code], log, timeout)
    assert clock["returncode"] != 0 and 0 < clock["wall_s"] < 5
    assert clock["timed_out"] == (timeout < 1)


def test_attempts_and_private_binding(tmp_path, monkeypatch):
    original = direct3_run.direct3_cycles
    assert set(sustain_run.recipe()) - direct3_run.recipe().keys() == {
        "sustain_cycles",
        "sustain_run",
    }
    monkeypatch.setattr(sustain_run.dispatch_run, "swap", lambda: None)

    def fake(command, log, timeout):
        assert command[2] == "experiments.sustain_run"
        first = command[-2].name == "0001"
        if not first:
            (command[-2] / "delivery.json").write_text("{}")
        return {"returncode": int(first), "timed_out": False, "wall_s": 4.0}

    monkeypatch.setattr(sustain_run, "measure", fake)
    for result in (1, 0):
        assert sustain_run.timed("original", "unused", tmp_path, 60) == result
    with pytest.raises(ValueError, match="Already delivered"):
        sustain_run.timed("original", "unused", tmp_path, 60)
    assert len(sustain_run.attempts(tmp_path, "original")) == 2
    assert direct3_run.direct3_cycles is original


def test_continuous_delivery_uses_animation_script(tmp_path, monkeypatch):
    """Exercise the real Direct delivery path up to each external process boundary."""
    import test_direct3 as fake

    from experiments import rapidbuild, window_plan
    from experiments.alloy_cycles import digest, write

    calls = []

    def build(root, shot, payload, preset, blender, export):
        assert preset == "hero" and not export
        calls.append("build")
        fake.build(root, shot, "sustain")
        assert payload == (root / "design" / f"{shot}.json").read_bytes()
        return read(root / "design" / f"{shot}-receipt.json")

    def produce(command, dest, scratch, job, result):
        assert command[command.index("-P") + 1].samefile(sustain_cycles.__file__)
        assert tmp_path / "design/edit.blend" in command
        assert job["frames"] == list(range(1, 97))
        calls.append("render")
        write(dest / "plan.json", window_plan.schedule(job, None))
        writes = [
            {
                "frame": i,
                "guard": {},
                "rect": [0, 0, 1920, 1080],
                "rgb_sha256": str(i),
                "seconds": 0.05,
                "pose_source": "render_graph",
            }
            for i in job["frames"]
        ]
        write(dest / "worker.json", {"writes": writes})
        yield from job["frames"]
        result.update(
            job=job,
            writes=writes,
            fraction=1.0,
            unique_rgb=96,
            settings=fake.settings(),
            plan_s=0.1,
            animation_s=5,
            invocations=1,
            worker={"wall_s": 6},
            plan_sha256=digest(dest / "plan.json"),
            worker_sha256=digest(dest / "worker.json"),
        )
        (dest / "cycles.log").touch()

    def encode(frames, path, size, validate):
        assert size == (1920, 1080)
        hashes = list(map(str, frames))
        validate()
        calls.append("verify")
        path.write_bytes(b"stand-in")
        return {"rgb_sha256": hashes, "decoded_rgb_sha256": hashes, "movie_sha256": digest(path)}

    monkeypatch.setattr(rapidbuild, "build", build)
    monkeypatch.setattr(rapidbuild.forge, "inspect", lambda _: {"passed": True})
    monkeypatch.setattr(rapidbuild.forge, "certify", lambda _: {"passed": True})
    monkeypatch.setattr(direct3_run.window_run, "produce", produce)
    monkeypatch.setattr(direct3_run.duet, "encode", encode)
    sustain_run.deliver("edit", "unused", tmp_path)
    receipt = read(tmp_path / "delivery.json")
    assert calls == ["build", "render", "verify"]
    assert receipt["route"] == "sustain" and receipt["kernels"] == sustain_run.recipe()
    assert receipt["cycles_log"] == digest(tmp_path / "movie/cycles.log")
    assert direct3_run.direct3_cycles is sustain_cycles.direct
