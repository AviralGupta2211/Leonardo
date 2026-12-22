"""CPU-only checks for the six additional poses. No archive or worker required."""

import json
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from experiments import alloy_transfer, fusion_shader
from experiments import priority_extra as extra


def test_fixed_guided_schedule():
    assert extra.FRAMES == [19, 53, 82] and extra.SPLIT == "6/2"
    assert not set(extra.FRAMES).intersection(extra.priority.FRAMES)
    assert len(extra.ORDER) == len(set(extra.ORDER)) == 6
    for shot, arm in extra.ORDER:
        args = extra.settings(Path("root"), Path("run"), shot, arm)
        assert args.frames == "19,53,82" and args.height == 1080
        assert (args.samples, args.mode, args.seed, args.iterations) == (4, 1, 37, 2)
        assert args.shader == Path(f"run/beauty/fusion-{arm}.metal")


def test_plan_uses_only_cold_rapid_and_freezes_six_masks(monkeypatch):
    identity = fusion_shader.source(alloy_transfer.source([0.5] * alloy_transfer.SIZE).encode())
    build = {
        "sha256": {
            "relay": extra.WORKER_SHA,
            "fusion.metal": sha256(identity).hexdigest(),
        }
    }
    calls = []

    def estimate(rgb, previous, risk):
        assert previous is None
        calls.append(rgb[0])
        for i in range(len(risk)):
            risk[i] = i

    def scene(root, shot, *args):
        offset = 0 if shot == "original" else 100
        return {
            "frames": [{"camera": [i + offset, 0, 0], "lights": [[0, 1, 2, 3]]} for i in range(96)]
        }, {}

    def previews(root, shot, scene, dispatch):
        return {f: bytes([f]) * (1920 * 1080 * 3) for f in extra.FRAMES}, {"selected_gpu_s": 1}

    monkeypatch.setattr(extra, "TemporaryDirectory", lambda **kw: nullcontext("."))
    monkeypatch.setattr(extra.priority, "compile_detector", lambda *a: estimate)
    monkeypatch.setattr(extra.fusion_record, "verify_build", lambda *a: build)
    monkeypatch.setattr(extra.relay_run, "inputs", scene)
    monkeypatch.setattr(extra.quota_record, "aligned", lambda *a: None)
    monkeypatch.setattr(extra, "previews", previews)
    monkeypatch.setattr(extra, "read_hashed", lambda p: ({}, extra.direct3_record.DISPATCH_SHA))
    monkeypatch.setattr(Path, "read_bytes", lambda p: identity)
    manifest, times, programs = extra.plan(Path("."), Path("run"), Path("detector"))
    assert calls == [19, 53, 82] * 2 and len(manifest["poses"]) == 6
    assert programs["uniform"] == identity and programs["priority"] != programs["inverted"]
    assert b"return 2u+4u*" in programs["priority"]
    for i, pose in enumerate(manifest["poses"].values()):
        key = extra.shader.pose_key(pose["eye"])
        assert f"case {key}u: base={i * 255}u;".encode() in programs["priority"]
    masks = extra.shader.allocate(range(8160), "6/2")
    for pose in manifest["poses"].values():
        assert pose["spp_sha256"] == {a: sha256(m).hexdigest() for a, m in masks.items()}
    extra.priority.check_costs({**times, "stage_files_s": 0.01}, manifest)


def test_movie_indices_and_rgb_pin(monkeypatch):
    hashes = [sha256(bytes([f]) * 3).hexdigest() for f in range(1, 97)]
    row = {"movie": "mp4", "movie_receipt": "receipt", "rgb_sha256": hashes}
    movie = {"sink": {"movie_sha256": "mp4", "rgb_sha256": hashes, "decoded_rgb_sha256": hashes}}
    monkeypatch.setattr(extra, "SIZE", (1, 1))
    monkeypatch.setattr(extra, "read_hashed", lambda p: (movie, "receipt"))
    monkeypatch.setattr(extra, "digest", lambda p: "mp4")

    def decode(command):
        assert "select='eq(n,18)+eq(n,52)+eq(n,81)'" in command
        return b"".join(bytes([f]) * 3 for f in extra.FRAMES)

    monkeypatch.setattr(extra.subprocess, "check_output", decode)
    assert extra.selected(Path("."), row)[1][53] == bytes([53]) * 3
    hashes[52] = hashes[53]
    with pytest.raises(ValueError, match="Changed RGB"):
        extra.selected(Path("."), row)


def test_score_all_blocks_and_compare_identities(monkeypatch):
    ref = Image.new("RGB", (32, 24))
    refs = {(shot, f): ref for shot in extra.SHOTS for f in extra.FRAMES}
    cases, images = {}, {}
    for shot, arm in extra.ORDER:
        paths, writes = [], []
        for f in extra.FRAMES:
            path = f"{shot}-{arm}-{f}"
            paths.append(path)
            image = images[path] = ref.copy()
            if arm == "uniform":
                image.paste("white", (0, 0, 16, 16))
            elif arm == "inverted":
                image.paste("white", (16, 16, 32, 24))
            writes.append({"sha256": path, "worker": {"setup_s": 1, "gpu_s": 0.25}})
        cases[shot, arm] = (
            paths,
            {
                "project": shot,
                "device": "cpu",
                "triangles": "test",
                "code": {},
                "wall_s": 4,
                "setup_s": 0.5,
                "worker": {"wall_s": 3},
                "writes": writes,
            },
        )

    def pinned(path, pin):
        assert path == pin
        return images.pop(path)

    monkeypatch.setattr(extra.quota_record, "pinned", pinned)
    monkeypatch.setattr(extra, "verify", lambda *a: cases)
    monkeypatch.setattr(extra, "references", lambda *a: (refs, {}))
    report = extra.score(None, None, {"poses": {}}, {"shared_plan_wall_s": 2})
    assert not images
    summary = report["summary"]
    assert summary["uniform"]["blocks"] == 24
    assert summary["priority"]["failures"] == 0 and summary["priority"]["resolved"] == 6
    inverted = summary["inverted"]
    assert inverted["introduced"] == inverted["resolved"] == inverted["failures"] == 6
    assert inverted["retained"] == 0 and inverted["peak_rgb8"] == 255
    assert inverted["rgb_mae"] == inverted["rgb_mse"] == pytest.approx(1 / 6)
    assert inverted["beauty"]["gpu_s"] == 1.5
    assert summary["priority"]["delta_vs_uniform"]["failures"] == -6
    assert report["results"]["inverted"][0]["probes"][0]["min_block_xyxy"] == [16, 16, 32, 24]
    assert report["settings"]["theoretical_primary_per_frame"] == 8294400
    json.dumps(report, allow_nan=False)


def test_reject_changed_study_and_archive_outputs(monkeypatch):
    monkeypatch.setattr(extra, "read_hashed", lambda p: ({}, "invalid"))
    with pytest.raises(ValueError, match="Changed Direct3 study"):
        extra.references(Path("."), {})
    for dest in ("delivery/new", "forge/hero/new"):
        with pytest.raises(ValueError, match="Inside archive"):
            extra.main([".", dest, "--detector", "unused", "--capture"])


def test_verify_binds_shader_and_frame_order(monkeypatch):
    manifest = {"build": {"sha256": {"relay": "worker"}}, "shaders": {"uniform": "program"}}
    code = {"relay": "worker", "fusion-uniform.metal": "program"}
    scene = {"project": "original", "triangles": "mesh"}
    receipt = {
        **scene,
        "code": code,
        "backend": "relay",
        "device": "test",
        "frames": [19, 53, 82],
        "size": [1920, 1080],
        "samples": 4,
        "mode": 1,
        "seed": 37,
        "iterations": 2,
        "writes": [{"frame": f} for f in extra.FRAMES],
    }
    monkeypatch.setattr(extra, "ORDER", [("original", "uniform")])
    monkeypatch.setattr(extra.relay_run, "inputs", lambda *a: (scene, code))
    monkeypatch.setattr(extra.quota_record, "aligned", lambda *a: None)
    monkeypatch.setattr(extra, "read", lambda p: receipt)
    monkeypatch.setattr(extra.relay_record, "check_times", lambda r: None)
    monkeypatch.setattr(Path, "glob", lambda p, g: [p / f"frame_{f:04d}.png" for f in extra.FRAMES])
    root, dest = Path("."), Path("run")
    assert extra.verify(root, dest, manifest)
    receipt["writes"].reverse()
    with pytest.raises(ValueError, match="Mismatched frame"):
        extra.verify(root, dest, manifest)
    code["fusion-uniform.metal"] = "changed"
    with pytest.raises(ValueError, match="Mismatched fusion-uniform"):
        extra.verify(root, dest, manifest)
