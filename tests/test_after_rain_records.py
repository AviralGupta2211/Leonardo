"""Sealed inputs, exclusive publication, interrupted shoots and stale bytes."""

import hashlib
import json
import os
import struct
from pathlib import Path

import pytest

from experiments.after_rain import records as r
from experiments.after_rain.shoot import arguments


def image(root, seal, i, f):
    # A plate receipt validates identity and the expected header. Actual
    # image decompression is a separate responsibility of the conform.
    path = r.plate(root, i, f)
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(r.PNG + struct.pack(">IIBB", 320, 180, 16, 2) + f"{i}:{f}".encode())
    row = {
        "manifest": seal,
        "sha256": r.digest(path),
        "seconds": 0.5,
        "hardware": "CPU",
        "shot": i,
        "frame": f,
    }
    r.write(path.with_suffix(".json"), row)
    return path


def shoot(path):
    path.mkdir()
    owner = path / "Scene.blend"
    owner.write_bytes(b"test data")
    spec = {
        "clock": [1, 240],
        "fps": 24,
        "width": 320,
        "samples": 16,
        "adaptive": 0.01,
        "scene": r.digest(owner),
        "sources": r.source_digests(),
    }
    r.write(path / "scene.json", spec)
    return r.digest(path / "scene.json"), spec


def test_recover_a_missing_handle(tmp_path):
    root, fresh = tmp_path / "source", tmp_path / "new"
    seal, spec = shoot(root)
    for i, f in r.coordinates():
        path = image(root, seal, i, f)
        if (i, f) == (1, 52):
            path.with_suffix(".json").unlink()
        if (i, f) == (2, 45):
            path.unlink()
    with pytest.raises(ValueError, match="incomplete"):
        r.inventory(root, seal, spec, partial=True)
    assert r.recover(root, seal, fresh) == [(1, 52), (2, 45)]
    assert r.plate(root, 1, 52).is_file() and not r.plate(fresh, 1, 52).exists()
    assert r.plate(root, 2, 45).with_suffix(".json").is_file()
    assert len(r.inventory(fresh, seal, spec, partial=True)[0]) == 262
    for i, f in ((1, 52), (2, 45)):
        image(fresh, seal, i, f)
    rows, log = r.inventory(fresh, seal, spec)
    assert len(rows) == log["plates"] == 264 and log["seconds"] == 132
    assert log["shots_s"] == [26, 32, 36, 38]
    with pytest.raises(ValueError, match="fresh"):
        r.recover(root, seal, fresh)


@pytest.mark.parametrize(
    "replacement",
    [
        {"hardware": "unexpected"},
        {"shot": True},
        {"frame": 2},
        {"frame": True},
        {"seconds": 0},
        {"seconds": True},
        {"hardware": ""},
        {"timing": 3},
        {"manifest": "0" * 64},
        {"sha256": "0" * 64},
    ],
)
def test_rejects_stale_plate(tmp_path, replacement):
    root = tmp_path / "source"
    seal, spec = shoot(root)
    proof = image(root, seal, 1, 1).with_suffix(".json")
    proof.write_bytes(r.canonical(r.read(proof) | replacement))
    with pytest.raises(ValueError):
        r.inventory(root, seal, spec, hardware="CPU", partial=True)


def test_receipts_include_timing_and_hardware(tmp_path):
    root = tmp_path / "source"
    seal, spec = shoot(root)
    proof = image(root, seal, 1, 1).with_suffix(".json")
    receipts = set()
    for changes in ({}, {"seconds": 5}, {"hardware": "GPU"}):
        proof.write_bytes(r.canonical(r.read(proof) | changes))
        report = r.inventory(root, seal, spec, partial=True)[1]
        receipts.add(report["receipts"])
    assert len(receipts) == 3


def test_rejects_duplicate_exposure_and_wrong_dimensions(tmp_path):
    root = tmp_path / "source"
    seal, spec = shoot(root)
    first = image(root, seal, 1, 48)
    other = image(root, seal, 2, 48)
    proof = other.with_suffix(".json")
    for data, error in ((first.read_bytes(), "repeated"), (b"xx", "RGB16")):
        other.write_bytes(data)
        proof.write_bytes(r.canonical(r.read(proof) | {"sha256": r.digest(other)}))
        with pytest.raises(ValueError, match=error):
            r.inventory(root, seal, spec, partial=True)


def test_rejects_corrupt_recovery_and_extra_files(tmp_path):
    root, out = tmp_path / "source", tmp_path / "clean"
    seal, spec = shoot(root)
    picture = image(root, seal, 1, 5)
    (picture.parent / "a.png").touch()
    with pytest.raises(ValueError, match="unexpected files"):
        r.inventory(root, seal, spec, partial=True)
    picture.write_bytes(b"other")
    with pytest.raises(ValueError, match="bad image"):
        r.recover(root, seal, out)
    assert not out.exists()
    (root / "Plates" / "extra").mkdir()
    with pytest.raises(ValueError, match="unexpected shot"):
        r.inventory(root, seal, spec, partial=True)


def test_manifest_and_owner_are_checked(tmp_path):
    root = tmp_path / "set"
    seal, spec = shoot(root)
    assert r.metadata(root, seal) == spec
    with pytest.raises(ValueError, match="changed build"):
        r.metadata(root, hashlib.sha256(b"else").hexdigest())
    with pytest.raises(ValueError, match="sha256"):
        r.metadata(root, 42)
    (root / "Scene.blend").write_bytes(b"revised")
    with pytest.raises(ValueError, match="changed owner"):
        r.metadata(root, seal)
    path = root / "scene.json"
    path.write_bytes(r.canonical(spec | {"sources": {}}))
    with pytest.raises(ValueError, match="author"):
        r.metadata(root, r.digest(path))
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="noncanonical"):
        r.read(path)


def test_no_linked_ancestors_or_shared_inodes(tmp_path):
    root = tmp_path / "dir"
    seal, _ = shoot(root)
    link = tmp_path / "link"
    link.symlink_to(root, target_is_directory=True)
    with pytest.raises(ValueError, match="linked"):
        r.metadata(link, seal)
    with pytest.raises(ValueError, match="linked"):
        r.write(link / "new.json", {})
    os.link(root / "Scene.blend", tmp_path / "alias")
    with pytest.raises(ValueError, match="unlinked"):
        r.metadata(root, seal)
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "absent")
    with pytest.raises(ValueError):
        r.fresh(dangling)


def test_render_arguments():
    path = Path("stage")
    args = arguments(["build", str(path)])
    assert (args.root, args.samples, args.width, args.threshold) == (path, 224, 1920, 0.009)
    args = arguments(["render", str(path), "1" * 64, "--frames", "1", "240"])
    assert args.frames == [1, 240] and args.device == "metal"
    for f in ("0", "241"):
        with pytest.raises(SystemExit):
            arguments(["render", str(path), "1" * 64, "--frames", f])


@pytest.mark.parametrize("published", [1, 2])
def test_interrupted_publication_with_staging_still_on_disk(tmp_path, monkeypatch, published):
    import sys
    from types import SimpleNamespace

    from experiments.after_rain import shoot as camera
    from experiments.iris import delivery

    src = tmp_path / "source"
    seal, spec = shoot(src)
    image(src, seal, 1, 1)
    out = r.plate(src, 1, 2)
    render = SimpleNamespace(filepath=None)
    scene = SimpleNamespace(render=render, frame_set=lambda f: None)

    def exposure(write_still):
        Path(render.filepath).write_bytes(r.PNG + struct.pack(">IIBB", 320, 180, 16, 2))
        return {"FINISHED"}

    ops = SimpleNamespace(render=SimpleNamespace(render=exposure))
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace(ops=ops))
    move = delivery._publish
    calls = []

    class Interruption(Exception):
        pass

    def abrupt(staging, dest):
        move(staging, dest)
        if dest.parent == out.parent:
            calls.append(dest)
            if len(calls) == published:
                rescued = tmp_path / "rescued"
                r.recover(src, seal, rescued)
                records, _ = r.inventory(rescued, seal, spec, partial=True)
                assert len(records) == published
                assert out.stat().st_nlink == 1
                raise Interruption

    monkeypatch.setattr(delivery, "_publish", abrupt)
    with pytest.raises(Interruption):
        camera.commit(out, 1, 2, scene, seal, "CPU", tmp_path)
    assert calls == [out, out.with_suffix(".json")][:published]
