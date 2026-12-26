"""Reconstruction assignments, native packets and replay with a CPU-only stand-in."""

import json
import struct
from dataclasses import replace
from hashlib import sha256
from itertools import count

import pytest
from PIL import Image

from experiments import recon_iv_native as native
from experiments import recon_iv_plan as plan
from experiments import recon_iv_run as run
from experiments.halo_run import digest, write
from experiments.recon_iv_run import Trial

ARMS = {
    "default": (0, 0),
    "high": (6, 0),
    "balanced": (5, 0),
    "fast": (4, 0),
    "linear": (6, 1),
    "guided": (6, 2),
    "detail": (6, 3),
}
SOURCES = [("hero", "original"), ("hero", "edit"), ("fill", "edit")]


def test_screen_rotates_sources_then_reverses_all_assignments():
    jobs = list(plan.panel())
    assert len(jobs) == 42 and plan.PAIRS == ((47, 48), (48, 49), (58, 59), (68, 69))
    paired = zip(jobs[:21], reversed(jobs[21:]), strict=True)
    for i, ((arm, first), (repeat, last)) in enumerate(paired):
        assert arm == repeat == list(ARMS)[i // 3]
        scene, name = SOURCES[(i // 3 + i % 3) % 3]
        tag = f"screen-{scene}-{name}-37-{arm}"
        assert first == Trial(tag, *ARMS[arm], scene, name, selected="1,47,48,49,58,59,68,69,96")
        assert (first.samples, first.seed, first.height, first.capture) == (4, 37, 1080, False)
        assert last == replace(first, tag=tag.replace("-37-", "-271-"), seed=271)
    controls = [("hero", "original", 360, "1,48"), ("fill", "edit", 1080, "58,69")]
    assert list(plan.controls()) == [
        (arm, Trial(f"raw-{scene}-{arm}", *config, scene, name, frames, height=h, capture=True))
        for scene, name, h, frames in controls
        for arm, config in ARMS.items()
    ]


def test_preflight_checks_even_the_last_destination_before_any_launch(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(Trial, "run", lambda trial, *_: calls.append(trial.tag))
    tags = [t.tag for _, t in (*plan.controls(), *plan.panel())]
    plan.capture(tmp_path, tmp_path)
    assert calls == tags and len(set(tags)) == 56
    calls.clear()
    (tmp_path / tags[-1]).symlink_to("absent")
    with pytest.raises(ValueError, match="Existing"):
        plan.capture(tmp_path, tmp_path)
    monkeypatch.setattr(plan, "controls", plan.panel)
    with pytest.raises(ValueError, match="Duplicate"):
        plan.capture(tmp_path, tmp_path)
    assert not calls


@pytest.mark.parametrize(
    "field,bad",
    [
        ("tag", "../x"),
        ("tag", "é"),
        ("quality", False),
        ("quality", 3),
        ("variant", True),
        ("variant", 4),
        ("seed", 2**31),
        ("seed", False),
        ("samples", 257),
        ("samples", True),
        ("height", 360.0),
        ("capture", 1),
        ("selected", "1,1"),
        ("selected", "96,1"),
    ],
)
def test_invalid_trials(field, bad):
    with pytest.raises(ValueError):
        replace(Trial("ok", 0, 0), **{field: bad})


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """Keep the real setup, input hashing, batch packing, PNG writing and validation."""
    build = tmp_path / "build"
    hero = build / "hero"
    design, export = hero / "design", hero / "exportoriginal"
    design.mkdir(parents=True)
    export.mkdir()
    (design / "original.blend").write_bytes(b"fixture")
    project = digest(design / "original.blend")
    audit = {"blend_sha256": project, "passed": True, "frames_checked": 96}
    write(design / "original-report.json", audit)
    (export / "tri.bin").write_bytes(bytes(128))
    pose = {"camera": [0] * 16, "transforms": [[0] * 12], "lights": [[0] * 16] * 4}
    scene = {
        "project": project,
        "triangles": digest(export / "tri.bin"),
        "sky": [0] * 3,
        "objects": [{"offset": 0, "count": 1}],
        "frames": [{"frame": f, **pose} for f in range(1, 97)],
    }
    write(export / "scene.json", scene)
    Image.new("RGB", (65**2, 65)).save(tmp_path / "agx.png")
    # Only the synthetic project is exempt from the external archive pins.
    monkeypatch.setattr(run.continuation_verify, "pinned", lambda *_: None)
    base = b"synthetic Fusion"
    monkeypatch.setattr(native, "TRACE", sha256(base).hexdigest())
    (hero / "relay").write_bytes(b"fixture")
    pins = {"relay": digest(hero / "relay"), "alloy_accel.h": digest(native.HERE / "alloy_accel.h")}
    for filename, data in native.generated(base).items():
        (build / filename).write_bytes(data)
        pins[filename] = sha256(data).hexdigest()
    meta = {"schema": "reconstruction-build/1", "profile": 2, "transfer": "shared", "sha256": pins}
    write(build / "build.json", meta)
    monkeypatch.setattr(run, "perf_counter", count(0, 5).__next__)

    def render(command, inp, log, folder, size, selected):
        assert command[:2] == [hero / "relay", build / "reconstruct.metal"]
        quality, variant = map(int, command[2:4])
        assert command[2:4] == [str(quality), str(variant)] and command[4:] in ([], [folder])
        assert size == (640, 360) and selected == [1, 48]
        assert struct.unpack("<8I", inp.read(32)) == (640, 360, 2, 1, 1, 4, 2, 271)
        writes = []
        for i, f in enumerate(selected, 1):
            w = run.relay_run.save_frame(folder, f, size, bytes([f]) * (640 * 360 * 3))
            w["worker"] = {
                "device": "fixture",
                "quality": quality,
                "variant": variant,
                "index": i,
                "setup_s": 0.5,
                "pose_s": 0.1,
                "wall_s": 2,
                "gpu_s": 1.5,
                "trace_s": 0.5,
                "reconstruction_span_s": 0.75,
                "display_s": 0.25,
                "reduce_s": 0.25 if variant else 0,
                "resolve_s": 0.25 if variant else 0,
            }
            if command[4:]:
                planes = {"film": 48, "resolved": 12}
                if variant:
                    planes.update(small=12, low=3)
                for kind, stride in planes.items():
                    with (folder / f"{kind}-{i}.f32").open("xb") as raw:
                        raw.write(struct.pack("<f", f))
                        raw.truncate(640 * 360 * stride)
            writes.append(w)
        return writes, {"cpu_s": 7, "wall_s": 4.75, "peak_rss_bytes": 1024}

    monkeypatch.setattr(run.relay_run, "render", render)
    return tmp_path


TRIAL = Trial("trial", 6, 1, selected="1,48", height=360, seed=271)


@pytest.mark.parametrize("variant", [0, 3])
def test_raw_replay_binds_planes_to_batch_index_and_rejects_corruption(studio, variant):
    trial = replace(TRIAL, variant=variant, capture=True)
    folder = studio / trial.tag
    result = trial.run(studio, studio)
    assert trial.receipt(studio, studio) == result
    assert str(studio) not in (folder / "result.json").read_text()
    kinds = {"film", "resolved", "small", "low"} if variant else {"film", "resolved"}
    for i, w in enumerate(result["writes"], 1):
        assert w["raw"] == {k: digest(folder / f"{k}-{i}.f32") for k in kinds}
    with pytest.raises(FileExistsError):
        trial.run(studio, studio)
    if not variant:
        for value in (False, 0.125):
            result["writes"][0]["worker"]["reduce_s"] = value
            with pytest.raises(ValueError, match="intervals"):
                run.check_stages(result)
    path = folder / "resolved-2.f32"
    with path.open("r+b") as stream:
        stream.write(struct.pack("<f", 1))
    with pytest.raises(ValueError, match="evidence"):
        trial.receipt(studio, studio)
    path.write_bytes(b"short")
    with pytest.raises(ValueError, match="size"):
        trial.receipt(studio, studio)


def test_screen_replay_rejects_type_aliases_dispatch_drift_and_impossible_intervals(studio):
    r = TRIAL.run(studio, studio)
    assert TRIAL.receipt(studio, studio) == r
    first, last = r["writes"]
    assert first["raw"] == last["raw"] == {}
    folder = studio / TRIAL.tag
    path = folder / "result.json"

    def reject(target, key, *changes):
        old = target[key]
        for value in changes:
            target[key] = value
            path.write_text(json.dumps(r))
            with pytest.raises(ValueError):
                TRIAL.receipt(studio, studio)
        target[key] = old

    reject(r, "frames", [True, 48], [1, 48.0])
    reject(r, "size", [640.0, 360], [640, 360.0])
    reject(r, "capture", 0)
    reject(first, "frame", True, 48)
    reject(first, "sha256", last["sha256"])
    reject(first["worker"], "index", True, 1.0)
    stage = last["worker"]
    reject(stage, "quality", 5, 6.0)
    reject(stage, "variant", True, 3)
    reject(stage, "reduce_s", 0, 0.5, float("inf"))
    reject(stage, "resolve_s", False, -0.25, 0.6, float("nan"))
    reject(stage, "gpu_s", 1.625)
    path.write_text(json.dumps(r))
    assert TRIAL.receipt(studio, studio) == r
    (folder / "low-1.f32").symlink_to("absent")
    with pytest.raises(ValueError, match="Unexpected capture"):
        TRIAL.receipt(studio, studio)


def test_rehashed_shader_cannot_replace_the_derived_program(studio):
    build = studio / "build"
    shader, manifest = build / "reconstruct.metal", build / "build.json"
    shader.write_bytes(shader.read_bytes() + b"\n")
    meta = run.read(manifest)
    meta["sha256"][shader.name] = digest(shader)
    manifest.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="build"):
        TRIAL.run(studio, studio)
    assert not (studio / TRIAL.tag).exists()


def test_input_change_during_dispatch_leaves_no_receipt(studio, monkeypatch):
    render = run.relay_run.render

    def changed(*args):
        result = render(*args)
        (studio / "agx.png").write_bytes(b"changed")
        return result

    monkeypatch.setattr(run.relay_run, "render", changed)
    with pytest.raises(ValueError, match="Changed input"):
        TRIAL.run(studio, studio)
    assert not (studio / TRIAL.tag / "result.json").exists()
