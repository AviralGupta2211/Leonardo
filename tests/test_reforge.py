"""Small CPU fixtures for live crop decisions. No Blender or archive is required."""

from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import reforge, reforge_cycles, reforge_run, take_metrics
from experiments.alloy_cycles import write
from experiments.lathe_record import read


def gray(value, size=(32, 16)):
    return Image.new("RGB", size, (value,) * 3)


def test_prospective_stress_and_padding():
    blank = gray(0, reforge.SIZE)
    neighbor = blank.copy()
    target = (1536, 0, 1920, 256)
    neighbor.paste("white", target)
    p = reforge.plan(blank, neighbor)
    assert p["core"] == list(target)
    assert p["border"] == [1504, 0, 1920, 288]
    assert p["stress"] == 255 * 24 * 16
    assert reforge.plan(blank, blank)["core"] == [0, 0, 384, 256]
    with pytest.raises(ValueError):
        reforge.plan(blank, gray(0))


def test_crop_origin_and_halo():
    p = {"core": [16, 0, 32, 16], "border": [8, 0, 32, 16]}
    preview = gray(50)
    tile = gray(255, (24, 16))
    tile.paste((100,) * 3, (8, 0, 24, 16))
    fixed = reforge.compose(preview, tile, p)
    assert fixed.getpixel((15, 0)) == (50,) * 3
    assert fixed.getpixel((16, 0)) == (100,) * 3
    assert preview.getpixel((16, 0)) == (50,) * 3
    with pytest.raises(ValueError):
        reforge.compose(preview, preview, p)
    info = reforge.diagnostics(gray(100), preview, fixed, p["core"])
    assert info["fixed"] == info["covered"] == info["failed_after_paste"] == 1
    assert info["recall"] == 0.5 and info["core_rgb_mae"] == 0


@pytest.mark.parametrize(
    ("field", "gate", "value"),
    [
        ("luma_mae", "max_luma_mae", 0.026),
        ("rgb_mae", "max_rgb_mae", 0.036),
        ("max_tile_mae", "max_tile_mae", 0.151),
        ("temporal_mae", "max_temporal_mae", 0.021),
        ("ssim", "min_ssim", 0.919),
        ("min_block_ssim", "min_block_ssim", 0.919),
    ],
)
def test_gate_parity(field, gate, value):
    clean, prev = take_metrics._measure(47, gray(100), gray(100), None)
    row, _ = take_metrics._measure(48, gray(100), gray(100), prev)
    assert reforge.defects(clean) == []
    row[field] = value
    assert (
        reforge.defects(row) == take_metrics._summary([clean, row], (32, 16))["defects"] == [gate]
    )


def test_live_fallback_and_histories(monkeypatch):
    monkeypatch.setattr(reforge, "SIZE", (32, 16))
    monkeypatch.setattr(reforge, "FULL", (0, 0, 32, 16))
    plans = {
        key: {"core": [0, 0, 16, 16], "border": [0, 0, 16, 16], "render_fraction": 0.5}
        for key in reforge.FRAMES
    }
    previews = {47: gray(104), 48: gray(96), 49: gray(100)}
    refs = {f: gray(100) for f in reforge.FRAMES}
    calls = []

    def render(frame, kind, rect):
        calls.append((frame, kind))
        if kind == "full":
            assert rect == reforge.FULL
            return gray(100), {"render_s": 2.0, "read_s": 0.01}
        return previews[frame].crop(rect), {"render_s": 0.25, "read_s": 0.01}

    result = reforge.evaluate(previews, plans, refs, render)
    assert calls == [(47, "crop"), (48, "crop"), (48, "full"), (49, "crop")]
    assert result["attempts"][1]["crop"]["defects"] == ["max_temporal_mae"]
    assert result["attempts"][2]["crop"]["metrics"]["temporal_mae"] == 0
    assert result["quality"]["crop_only"]["max_temporal_mae"] == 8 / 255
    assert result["quality"]["selected"]["passed"]
    assert result["costs"]["discarded_crop_render_s"] == 0.25
    assert result["costs"]["rendered_frame_equivalents"] == 2.5

    def broken(frame, kind, rect):
        return gray(0).crop(rect), {"render_s": 1.0, "read_s": 0.01}

    result = reforge.evaluate(previews, plans, refs, broken)
    assert result["costs"]["failed_full_render_s"] == 3
    assert result["costs"]["fallback_frames"] == list(reforge.FRAMES)
    assert not result["quality"]["selected"]["passed"]


def test_worker_switches_border_in_one_scene(monkeypatch, tmp_path):
    scene = SimpleNamespace(render=SimpleNamespace())
    scene.frame_set = lambda f: setattr(scene, "frame_current", f)
    calls = []

    def render(write_still):
        assert write_still
        calls.append(
            (scene.frame_current, scene.render.use_border, scene.render.use_crop_to_border)
        )
        return {"FINISHED"}

    bpy = SimpleNamespace(
        context=SimpleNamespace(scene=scene),
        ops=SimpleNamespace(render=SimpleNamespace(render=render)),
    )
    monkeypatch.setattr(reforge_cycles.direct3_cycles, "configure", lambda bpy, job: {})
    monkeypatch.setattr(
        reforge_cycles.interval_stage, "state", lambda scene: {"frame": scene.frame_current}
    )
    write(tmp_path / "job.json", {"size": reforge.SIZE})
    crop = [64, 48, 512, 368]
    for i, request in enumerate(
        ((47, "crop", crop), (47, "full", reforge.FULL), (48, "crop", crop), None)
    ):
        reforge_cycles.publish(tmp_path / f"request-{i}.json", request)
    reforge_cycles.worker(bpy, tmp_path)
    assert calls == [(47, True, True), (47, False, False), (48, True, True)]
    assert read(tmp_path / "result-1.json")["pose"] == {"frame": 47}


def test_control_after_both_plans(monkeypatch, tmp_path):
    inspected = []

    def pinned(path, digest):
        inspected.append(path)
        if path == reforge_run.DIRECT:
            assert set(read(tmp_path / "new" / "plan.json")) == {"original", "edit"}
            raise ValueError("Changed Direct")
        return {
            "results": [
                {
                    "route": "rapid",
                    "shot": s,
                    "project": s,
                    "build_receipt": s,
                    "request": {},
                    "movie": s,
                    "clock": {"wall_s": 1},
                    "rgb_sha256": list(range(96)),
                }
                for s in ("original", "edit")
            ]
        }

    monkeypatch.setattr(reforge_run, "pinned", pinned)
    monkeypatch.setattr(
        reforge_run.direct3_run, "make_job", lambda folder, s: {"project": s, "build_sha256": s}
    )
    monkeypatch.setattr(reforge_run, "decode", lambda *args: {f: f for f in reforge.FRAMES})
    monkeypatch.setattr(reforge, "plan", lambda a, b: {"pair": [a, b]})
    with pytest.raises(ValueError, match="Changed Direct"):
        reforge_run.run(tmp_path, tmp_path / "new", None)
    assert inspected == [reforge_run.direct3_record.DISPATCH, reforge_run.DIRECT]
    with pytest.raises(FileExistsError):
        reforge_run.run(tmp_path, tmp_path / "new", None)
