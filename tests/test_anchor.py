"""Exercise the host CLI, worker protocol and real pixel metrics without Blender."""

import json
import runpy
import sys
from dataclasses import asdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, PngImagePlugin

from experiments import anchor
from leonardo.blender import runner
from leonardo.studio import runtime
from leonardo.studio.language import interpret
from leonardo.studio.runtime import Settings, read, sha, write

NUMBERS = [1, 25, 49, 73, 96]
SIZE = (352, 198)
GPU = "Apple test GPU"


@lru_cache
def png(level, tag, size=SIZE):
    # Include ancillary data so a decode/re-encode with identical pixels will fail.
    info = PngImagePlugin.PngInfo()
    info.add_text("source", tag)
    stream = BytesIO()
    Image.new("RGB", size, (level,) * 3).save(stream, format="PNG", pnginfo=info)
    return stream.getvalue()


def save(path, data):
    path.write_text(json.dumps(data, sort_keys=True))


def seal(folder, item):
    hashes = {
        p.relative_to(folder).as_posix(): sha(p)
        for p in folder.rglob("*")
        if p.is_file() and p.name != "checksums.json"
    }
    save(folder / "checksums.json", hashes)
    item.update(project=hashes["shot.blend"], evidence=sha(folder / "checksums.json"))


def studio(root, *, candidate=False, repair=False, legacy=False, seed=41, **changes):
    plan = dict(interpret("A horizontal lens shift across a blue teapot"), speed=2.0, seed=seed)
    report = {"plan": plan, "takes": [], "status": "technical_pass", "human_edits_inside_loop": 0}
    for i in range(1 + repair):
        folder = root / f"take-{i:02}"
        (folder / "frames").mkdir(parents=True)
        settings = asdict(Settings(width=SIZE[0], device="METAL", samples=8 if candidate else 12))
        settings.update(changes)
        if legacy:
            del settings["reuse"]
        if repair and not i:
            settings["ev"] = -2.0
        write(folder / "settings.json", settings)
        write(folder / "plan.json", plan)
        render = {
            "device": "CPU" if settings["device"] == "CPU" else GPU,
            "engine": "CYCLES",
            "objects": 5,
            "version": "4.5",
            "plan_sha256": sha(folder / "plan.json"),
            "samples": settings["samples"],
            "assets": {"sky.hdr": "a" * 64, "wood.jpg": "b" * 64}
            if settings["assets"] == "hybrid"
            else {},
        }
        if settings.get("reuse"):
            render["sensor"] = {"width": 450}
            (folder / "plate.png").write_bytes(png(90, "plate", (450, 198)))
        write(folder / "render.json", render)
        write(
            folder / "geometry.json",
            {
                "passed": True,
                "render_samples": settings["samples"],
                "errors": [],
                "engine": "CYCLES",
                "version": "4.5",
                "object_count": 5,
                "family": plan["family"],
                "camera": plan["camera"],
                "resolution": list(SIZE),
                "resolution_percentage": 100,
                "frame_start": 1,
                "frame_end": settings["frames"],
                "frame_step": 1,
                "fps": 24,
                "frames": [
                    {"frame": n, "bbox": [0.25, 0.25, 0.75, 0.75], "visible_hero_count": 1}
                    for n in range(1, settings["frames"] + 1)
                ],
                "framing": {"min_margin": 0.25},
            },
        )
        write(folder / "pixels.json", {"passed": i == repair})
        (folder / "shot.blend").write_bytes(f"project {candidate} {i}".encode())
        (folder / "preview.mp4").write_bytes(b"movie")
        for n in range(1, settings["frames"] + 1):
            offset = (4 if n < 73 else -4) if candidate else (30 if n == 96 else 0)
            level = 70 + n + offset if i == repair else 25
            (folder / f"frames/frame_{n:04}.png").write_bytes(png(level, str(candidate)))
        item = {
            "take": folder.name,
            "settings": settings,
            "render": render,
            "accepted": True,
            "technical_pass": i == repair,
            "defects": [] if i == repair else ["dark"],
            "p95": 0.1 if i != repair else 0.5,
        }
        seal(folder, item)
        report["takes"].append(item)
        report["selected"] = folder.name
    write(root / "report.json", report)
    return folder


@pytest.fixture(autouse=True)
def no_process(monkeypatch):
    monkeypatch.setattr(runner, "locate_blender", lambda: "fake-blender")
    monkeypatch.setattr(runtime, "launch", lambda *_: pytest.fail("Unexpected render"))


def fake_blender(monkeypatch, *, gpu=GPU, change=None):
    calls = []

    def launch(argv, log):
        out = Path(argv[-1])
        project = out / "shot.blend"
        assert argv[:5] == [
            "fake-blender",
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            str(project),
        ]
        assert argv[5:-1] == [
            "--python-exit-code",
            "1",
            "--python",
            str(Path(anchor.__file__).resolve()),
            "--",
        ]
        assert log == out / "blender.log"
        job = read(out / "job.json")
        render = SimpleNamespace(
            fps=24,
            fps_base=1,
            engine="CYCLES",
            resolution_percentage=100,
            use_border=False,
            resolution_x=352,
            resolution_y=198,
            image_settings=SimpleNamespace(file_format="PNG", color_mode="RGB"),
        )
        metal = job["device"] == "METAL"
        cycles = SimpleNamespace(
            samples=job["original_samples"],
            device="GPU" if metal else "CPU",
            use_adaptive_sampling=False,
            time_limit=0,
        )
        scene = SimpleNamespace(
            render=render,
            cycles=cycles,
            use_nodes=False,
            frame_start=1,
            frame_end=96,
            frame_step=1,
            get=lambda k: job[k],
            view_settings=SimpleNamespace(exposure=0),
            frame_set=lambda n: setattr(scene, "frame_current", n),
        )
        devices = [SimpleNamespace(type="CPU", use=True), SimpleNamespace(type="METAL", name=gpu)]
        prefs = SimpleNamespace(refresh_devices=lambda: None, devices=devices)
        context = SimpleNamespace(
            scene=scene,
            view_layer=SimpleNamespace(samples=12),
            preferences=SimpleNamespace(addons={"cycles": SimpleNamespace(preferences=prefs)}),
        )

        def still(*, write_still):
            n = scene.frame_current
            assert write_still and context.view_layer.samples == 0
            assert Path(render.filepath) == out / f"frames/frame_{n:04}.png"
            if metal:
                assert prefs.compute_device_type == "METAL"
                assert [d.use for d in devices] == [False, True]
            calls.append((n, cycles.samples))
            Path(render.filepath).write_bytes(png(70 + n, "anchor"))
            return {"FINISHED"}

        bpy = SimpleNamespace(
            data=SimpleNamespace(filepath=str(project)),
            app=SimpleNamespace(version_string="4.5"),
            context=context,
            ops=SimpleNamespace(render=SimpleNamespace(render=still)),
        )
        with monkeypatch.context() as patch:
            patch.setitem(sys.modules, "bpy", bpy)
            patch.setattr(sys, "argv", argv)
            runpy.run_path(argv[-3], run_name="__main__")
        if change:
            change(out)

    monkeypatch.setattr(runtime, "launch", launch)
    return calls


def snapshot(root):
    return {p: (p.stat().st_mtime_ns, sha(p)) for p in root.rglob("*") if p.is_file()}


def test_cli_reopens_selected_copy_and_measures_against_one_shared_anchor(tmp_path, monkeypatch):
    a, b, out = tmp_path / "ref", tmp_path / "test", tmp_path / "output"
    first = studio(a, repair=True, legacy=True)
    second = studio(b, candidate=True, reuse=True)
    before = snapshot(tmp_path)
    calls = fake_blender(monkeypatch)
    anchor.main([str(a), str(b), str(out), "--device", "METAL", "--samples", "64"])
    result = read(out / "anchor.json")
    assert calls == [(n, 64) for n in NUMBERS]
    assert result["frames"] == NUMBERS and result["size"] == list(SIZE)
    assert result["project_sha256"] == sha(out / "shot.blend") == sha(first / "shot.blend")
    assert result["sources"]["reference"]["selected"] == "take-01"
    assert snapshot(a) | snapshot(b) == before
    for label, take in (("reference", first), ("candidate", second)):
        source = result["sources"][label]
        assert source["report_sha256"] == sha(take.parent / "report.json")
        assert source["manifest_sha256"] == sha(take / "checksums.json")
        assert source["manifest"] == read(take / "checksums.json")
    for i, (n, row) in enumerate(zip(NUMBERS, result["evidence"], strict=True), 1):
        assert row["frame"] == n and row["scratch_frame"] == i
        for label, take in (("reference", first), ("candidate", second), ("anchor", out)):
            src = take / f"frames/frame_{n:04}.png"
            copy = out / "scratch" / label / f"frame_{i:04}.png"
            assert sha(src) == sha(copy) == row["sha256"][label]
            assert not copy.samefile(src)

    ref = result["comparisons"]["reference"]
    assert ref["worst_frame"] == 96
    assert set(ref["still"]["worst_frames"].values()) == {96}
    assert ref["still"]["mean_rgb_mae"] == pytest.approx(6 / 255)
    assert ref["sparse_temporal"]["worst_transition"] == [73, 96]
    candidate = result["comparisons"]["candidate"]
    assert candidate["still"]["passed"]
    assert candidate["still"]["max_luma_mae"] == pytest.approx(4 / 255)
    temporal = candidate["sparse_temporal"]
    assert not temporal["passed"] and temporal["worst_transition"] == [49, 73]
    assert temporal["max_temporal_mae"] == pytest.approx(8 / 255)
    assert candidate["worst_frame"] == 73
    assert result["matched_quality"] == "inconclusive"
    assert result["total_s"] >= result["blender_s"] + result["comparison_s"] >= 0
    assert result["cpu_s"] >= 0 and result["model_cpu_s"] == 0
    assert result["blender_cpu_s"] >= 0 and result["comparison_cpu_s"] >= 0


def test_cpu_and_custom_samples(tmp_path, monkeypatch):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "out"
    studio(a, device="CPU")
    studio(b, device="CPU", candidate=True)
    calls = fake_blender(monkeypatch)
    result = anchor.anchor(a, b, out, samples=128)
    assert result == read(out / "anchor.json")
    assert calls == [(n, 128) for n in NUMBERS]
    assert result["render"]["device_name"] == "CPU"


@pytest.fixture
def pair(tmp_path):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "out"
    studio(a)
    studio(b, candidate=True)
    return a, b, out


@pytest.mark.parametrize(
    "changes",
    [
        {"frames": 95},
        {"frames": 97},
        {"ev": 1.0},
        {"framing": 1.5},
        {"seed": 12},
        {"device": "CPU"},
        {"assets": "hybrid"},
        {"reuse": 1},
    ],
)
def test_incompatible_runs_cannot_start_render(tmp_path, changes):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "out"
    studio(a)
    studio(b, **changes)
    with pytest.raises(ValueError):
        anchor.anchor(a, b, out, device="METAL")
    assert not out.exists()


@pytest.mark.parametrize(
    "damage",
    [
        "device",
        "version",
        "samples",
        "selected",
        "status",
        "manifest",
        "unselected_frame",
        "project",
        "symlink",
        "unexpected_frame",
        "invalid_png",
        "report_settings",
        "geometry_samples",
        "geometry_timeline",
        "geometry_resolution",
        "geometry_engine",
    ],
)
def test_reject_tampering_before_render(pair, damage):
    a, b, out = pair
    folder = b / "take-00"
    report = read(b / "report.json")
    item = report["takes"][0]
    frame = folder / "frames/frame_0002.png"
    if damage in ("device", "version", "samples"):
        item["render"][damage] = 12 if damage == "samples" else "different"
        save(folder / "render.json", item["render"])
        seal(folder, item)
    elif damage in {"geometry_timeline", "geometry_resolution", "geometry_engine"}:
        field, value = {
            "geometry_timeline": ("frame_end", 12),
            "geometry_resolution": ("resolution", [16, 9]),
            "geometry_engine": ("engine", "OTHER"),
        }[damage]
        geom = folder / "geometry.json"
        save(geom, {**read(geom), field: value})
        seal(folder, item)
    elif damage == "geometry_samples":
        save(folder / "geometry.json", {"passed": True, "render_samples": 999})
        seal(folder, item)
    elif damage == "selected":
        report["selected"] = "../a/take-00"
    elif damage == "status":
        report["status"] = "error"
    elif damage == "report_settings":
        item["settings"]["samples"] = 6
    elif damage == "manifest":
        path = folder / "checksums.json"
        hashes = read(path)
        del hashes["frames/frame_0002.png"]
        save(path, hashes)
        item["evidence"] = sha(path)
    elif damage == "symlink":
        frame.rename(b / "outside.png")
        frame.symlink_to(b / "outside.png")
    elif damage == "unexpected_frame":
        (frame.parent / "other.PNG").write_bytes(frame.read_bytes())
    elif damage == "project":
        (folder / "shot.blend").write_bytes(b"replaced")
    else:
        frame.write_bytes(b"broken")
        if damage == "invalid_png":
            seal(folder, item)
    save(b / "report.json", report)
    with pytest.raises((ValueError, RuntimeError)):
        anchor.anchor(a, b, out, device="METAL")
    assert not out.exists()


def test_paths_samples_and_requested_device(pair):
    a, b, out = pair
    out.mkdir()
    alias = out / "alias"
    alias.symlink_to(b, target_is_directory=True)
    dangling = out / "dangling"
    dangling.symlink_to(out / "missing")
    for path in (out, a / "nested", b / "new", alias / "nested", dangling):
        with pytest.raises(ValueError, match="fresh"):
            anchor.anchor(a, b, path, device="METAL")
    with pytest.raises(ValueError, match="distinct"):
        anchor.anchor(b, alias, out / "new", device="METAL")
    for options in ({"device": "CPU"}, {"samples": True}, {"samples": 0}, {"samples": 1025}):
        with pytest.raises(ValueError):
            anchor.anchor(a, b, out / "new", **options)
    assert not (a / "nested").exists() and not (b / "nested").exists()


def test_worker_rejects_other_hardware(pair, monkeypatch):
    calls = fake_blender(monkeypatch, gpu="Other GPU")
    with pytest.raises(ValueError, match="unavailable"):
        anchor.anchor(*pair, device="METAL")
    assert not calls


@pytest.mark.parametrize("damage", ["source", "report", "manifest", "size", "missing", "metadata"])
def test_changed_inputs_and_invalid_worker_output_never_publish(pair, monkeypatch, damage):
    a, b, out = pair

    def change(dest):
        frame = dest / "frames/frame_0025.png"
        if damage == "source":
            (b / "take-00/frames/frame_0025.png").write_bytes(png(11, "edited"))
        elif damage == "report":
            (a / "report.json").write_text("{}")
        elif damage == "manifest":
            (b / "take-00/checksums.json").write_text("{}")
        elif damage == "size":
            frame.write_bytes(png(10, "wrong", (256, 144)))
        elif damage == "missing":
            frame.rename(dest / "lost.png")
        else:
            save(dest / "render.json", dict(read(dest / "render.json"), samples=2))

    fake_blender(monkeypatch, change=change)
    with pytest.raises((ValueError, RuntimeError)):
        anchor.anchor(a, b, out, device="METAL")
    assert not (out / "anchor.json").exists()


def test_reject_different_packed_assets_at_same_settings(tmp_path):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "out"
    studio(a, assets="hybrid")
    folder = studio(b, assets="hybrid", candidate=True)
    report = read(b / "report.json")
    item = report["takes"][0]
    item["render"]["assets"]["sky.hdr"] = "c" * 64
    save(folder / "render.json", item["render"])
    seal(folder, item)
    save(b / "report.json", report)
    with pytest.raises(ValueError, match="resources"):
        anchor.anchor(a, b, out, device="METAL")
    assert not out.exists()


@pytest.mark.parametrize("changed", ["scratch/reference/frame_0001.png", "frames/frame_0049.png"])
def test_evidence_cannot_change_during_comparison(pair, monkeypatch, changed):
    from leonardo.studio import images

    fake_blender(monkeypatch)
    out = pair[-1]
    compare = images.compare

    def tamper(*args):
        result = compare(*args)
        (out / changed).write_bytes(png(2, "different"))
        return result

    monkeypatch.setattr(images, "compare", tamper)
    with pytest.raises(ValueError, match="changed"):
        anchor.anchor(*pair, device="METAL")
    assert not (out / "anchor.json").exists()
