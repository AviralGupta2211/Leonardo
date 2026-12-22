"""CPU-only tests with the pinned Direct settings and small synthetic images."""

from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from experiments import caliper as run
from experiments import caliper_cycles as worker
from experiments.alloy_cycles import digest, write
from experiments.lathe_record import read


@pytest.mark.parametrize("shot", ["original", "edit"])
def test_schedule_and_reset(shot):
    order = list(worker.schedule(shot))
    routes = ["baseline", "raw8", "exact8", "fast", "balanced", "raw1"]
    if shot == "edit":
        routes.reverse()
    assert order == [("warmup", 48)] + [(r, f) for r in routes for f in (1, 48, 96)]
    baseline = read(run.DIRECT)["shots"][shot]["settings"]
    cycles = NS(**{prop: baseline[k] for k, prop in worker.KNOBS.items()})
    for route, _ in order:
        worker.apply(cycles, baseline, route)
        assert cycles.samples == (1 if route == "raw1" else 8)
        assert cycles.use_denoising == (route not in ("raw1", "raw8"))
        assert cycles.use_adaptive_sampling == (route != "exact8")
        assert cycles.denoising_quality == ("BALANCED" if route == "balanced" else "HIGH")
        assert cycles.denoising_prefilter == ("FAST" if route == "fast" else "ACCURATE")


def fake_blender(control, monkeypatch):
    base = control["settings"]
    cycles = NS(
        **base["bounces"],
        **{p: base[k] for k, p in worker.KNOBS.items()},
        device="GPU",
        seed=37,
        use_animated_seed=False,
        adaptive_min_samples=0,
        sampling_pattern="AUTOMATIC",
        adaptive_threshold=base["threshold"],
        pixel_filter_type="BOX",
        use_sample_subset=False,
        use_layer_samples="USE",
        time_limit=0.0,
        denoiser="OPENIMAGEDENOISE",
        denoising_use_gpu=True,
        denoising_input_passes="RGB_ALBEDO_NORMAL",
    )
    render = NS(
        engine="CYCLES",
        fps=24,
        fps_base=1.0,
        use_persistent_data=True,
        use_border=False,
        resolution_x=1920,
        resolution_y=1080,
        resolution_percentage=100,
        dither_intensity=0.0,
        image_settings=NS(file_format="TARGA_RAW", color_mode="RGB", color_depth="8"),
    )

    class Scene(NS):
        def __getitem__(self, key):
            return {"forge_preset": "hero"}[key]

        def frame_set(self, frame):
            self.frame_current = frame

    scene = Scene(
        cycles=cycles,
        render=render,
        objects=[NS(type="MESH")] * base["meshes"],
        camera=NS(name="Track"),
        view_settings=NS(view_transform="AgX", look=base["look"]),
    )
    layer = NS(samples=0, cycles=NS(use_denoising=True, denoising_store_passes=False))
    device = NS(name=base["devices"][0], use=True)
    prefs = NS(
        compute_device_type="METAL",
        devices=[device],
        metalrt="AUTO",
        kernel_optimization_level="FULL",
        find_existing_device_entry=lambda _: device,
        get_device_list=lambda _: [(device.name, "METAL", "id", False, True, True)],
    )
    context = NS(
        scene=scene, view_layer=layer, preferences=NS(addons={"cycles": NS(preferences=prefs)})
    )

    def still(write_still):
        assert write_still
        print(f"Fra:{scene.frame_current} | Sample 1/{cycles.samples} (Using optimized kernels)")
        color = scene.frame_current + (0 if cycles.use_denoising else 100)
        Image.new("RGB", run.SIZE, (color,) * 3).save(render.filepath)
        return {"FINISHED"}

    monkeypatch.setattr(worker.direct3_cycles, "configure", lambda bpy, job: base)
    monkeypatch.setattr(
        worker.direct3_cycles.interval_stage,
        "state",
        lambda s: control["poses"][s.frame_current - 1],
    )
    return NS(
        context=context,
        app=NS(version_string=base["blender"], build_hash=b"test"),
        ops=NS(render=NS(render=still)),
    )


@pytest.fixture
def captured(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run, "SIZE", (32, 32))
    control = read(run.DIRECT)["shots"]["edit"]
    write(tmp_path / "job.json", worker.request(control["job"]))
    worker.render(fake_blender(control, monkeypatch), tmp_path)
    log = tmp_path / "cycles.log"
    log.write_text(capsys.readouterr().out)
    write(
        tmp_path / "clock.json",
        {
            "wall_s": 100,
            "exit": 0,
            "log_sha256": digest(log),
            "script_sha256": digest(Path(worker.__file__)),
            "worker_sha256": digest(tmp_path / "worker.json"),
        },
    )
    return tmp_path, control, {f: Image.new("RGB", run.SIZE, (f,) * 3) for f in worker.FRAMES}


def test_offline_score_preserves_failure_and_excludes_warmup(captured):
    result = run.score(*captured)
    assert len(result["probes"]) == 18
    assert "vs_direct" not in result["warmup"]
    assert result["routes"]["raw8"]["failed_frames"] == [1, 48, 96]
    assert result["routes"]["baseline"]["failed_frames"] == []
    assert result["hardware"]["metalrt"] == "AUTO"
    first = result["probes"][0]
    assert first["vs_direct"]["temporal_mae"] is None
    assert first["cycles_progress"] == ["Sample 1/1 (Using optimized kernels)"]
    assert "min_block_ssim" in first["vs_current"]["spatial_failures"]
    for row in result["probes"]:
        row["seconds"] = {"baseline": 3, "raw8": 2, "raw1": 1}.get(row["route"], 4)
    diff = run.summarize(result["probes"])["differences"]
    assert diff["baseline_minus_raw8"]["paired_s"] == [1, 1, 1]
    assert diff["raw8_minus_raw1"]["mean_s"] == 1
    assert diff["baseline_minus_fast"]["mean_s"] == -1


@pytest.mark.parametrize(
    "change",
    [
        {"frame": 2},
        {"seconds": float("nan")},
        {"render_write_s": -1},
        {"pose": {}},
        {"settings": {}},
        {"route": "fast"},
    ],
)
def test_reject_bad_receipt(captured, change):
    folder, control, _ = captured
    report = read(folder / "worker.json")
    report["writes"][1].update(change)
    with pytest.raises(ValueError):
        run.check_rows(report, control, 100)


def test_reject_replaced_frame(captured):
    (captured[0] / "fast-48.tga").write_bytes(b"bad")
    with pytest.raises(ValueError, match="Changed exposure"):
        run.score(*captured)


def test_local_floor_alone_can_reject():
    a = Image.new("RGB", (256, 256), "gray")
    b = a.copy()
    b.paste("black", (0, 0, 4, 4))
    assert run.compare(48, a, b)["spatial_failures"] == ["min_block_ssim"]


def test_wrong_direct_rgb(monkeypatch):
    monkeypatch.setattr(run, "SIZE", (1, 1))
    monkeypatch.setattr(run.subprocess, "check_output", lambda _: bytes(9))
    with pytest.raises(ValueError, match="Wrong Direct RGB"):
        run.references(Path("unused"), read(run.DIRECT)["shots"]["original"])


def test_both_shots_stay_unqualified(tmp_path, monkeypatch, capsys):
    root = tmp_path / "probes"
    out = tmp_path / "report.json"
    controls = read(run.DIRECT)["shots"]
    monkeypatch.setattr(run, "controls", lambda _: controls)
    monkeypatch.setattr(run, "SIZE", (32, 32))
    monkeypatch.setattr(
        run,
        "references",
        lambda *_: {f: Image.new("RGB", run.SIZE, (f,) * 3) for f in worker.FRAMES},
    )
    calls = []

    def simulate(cmd, *, stdout, **kwargs):
        folder = cmd[-1]
        calls.append(folder.name)
        assert cmd[4] == direct / f"direct3-{folder.name}/design/{folder.name}.blend"
        capsys.readouterr()
        worker.render(fake_blender(controls[folder.name], monkeypatch), folder)
        stdout.write(capsys.readouterr().out.encode())
        return NS(returncode=0, check_returncode=lambda: None)

    monkeypatch.setattr(run.subprocess, "run", simulate)
    direct = tmp_path / "archive"
    direct.mkdir()
    args = [str(direct), str(root)]
    run.main([*args, "--capture", __file__])
    assert calls == ["original", "edit"]
    run.main([*args, "--score", str(out)])
    data = read(out)
    assert data["delivery_qualified"] is data["temporal_assessed"] is False
    assert data["thresholds"] == run.take_metrics._LIMITS
    for shot in calls:
        assert data["shots"][shot]["routes"]["raw1"]["failed_frames"] == [1, 48, 96]
    with pytest.raises(ValueError, match="Existing report"):
        run.main([*args, "--score", str(out)])
