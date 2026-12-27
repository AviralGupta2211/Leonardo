"""Synthetic exchange fixtures retain all handles and the actual 48 kHz clocks."""

import hashlib
import json
import struct
import tempfile
import zlib
from pathlib import Path

import pytest

from experiments.studio_exchange import media


@pytest.mark.parametrize(
    "film,shots,cuts,revised,audio",
    [
        (
            "Forge",
            [("Survey", 1, 39), ("Contact", 37, 72), ("Drive", 73, 96)],
            [1, 37, 73],
            [1, 40, 73],
            "Mix Bearings Mesh",
        ),
        (
            "Iris",
            [
                ("Signature", 1, 64),
                ("Focus", 57, 136),
                ("Pupil", 129, 208),
                ("Lock", 201, 280),
                ("Portrait", 273, 360),
            ],
            [1, 61, 133, 205, 277],
            [1, 65, 133, 205, 277],
            "Mix Air Focus Blades Mount Contacts",
        ),
    ],
)
def test_plan(film, shots, cuts, revised, audio):
    title = {"name": "Titles", "folder": "Titles", "first": 277, "last": 360}
    edit = media.plan(film)
    assert edit == {
        "film": film,
        "size": [1920, 1080],
        "fps": 24,
        "frames": shots[-1][2],
        "shots": [
            {"name": name, "first": a, "last": b, "folder": f"Shots/0{i}"}
            for i, (name, a, b) in enumerate(shots, 1)
        ],
        "cuts": cuts,
        "revised": revised,
        "title": title if film == "Iris" else None,
        "audio": [name + ".wav" for name in audio.split()],
    }
    edit["shots"][0]["first"] = 500
    assert media.plan(film)["shots"][0]["first"] == 1
    with pytest.raises(ValueError):
        media.plan("unknown")


def _png(depth, color, seed=0, size=(2, 1), truncate=False):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", *size, depth, color, 0, 0, 0)
    stride = size[0] * (4 if color == 6 else 3) * depth // 8
    pixels = (b"\0" + bytes([seed]) * stride) * size[1]
    payload = zlib.compress(pixels)
    if truncate:
        payload = payload[:-4]  # Recalculate IDAT's CRC but leave zlib's trailer missing.
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", payload[:5])
        + chunk(b"IDAT", payload[5:])
        + chunk(b"IEND", b"")
    )


def _wav(bits, samples, extended=False, seed=0):
    def chunk(tag, data):
        return tag + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")

    width = bits // 4
    fmt = struct.pack("<HHIIHH", 65534 if extended else 1, 2, 48000, width * 48000, width, bits)
    if extended:
        fmt += struct.pack("<HHI", 22, bits, 3) + bytes.fromhex("0100000000001000800000aa00389b71")
    body = (
        chunk(b"fmt ", fmt) + chunk(b"JUNK", b"x") + chunk(b"data", bytes([seed]) * samples * width)
    )
    return chunk(b"RIFF", b"WAVE" + body)


@pytest.fixture
def stage(tmp_path, monkeypatch):
    # Shrink pixels only. Use a private tree and release the full-length PCM files immediately.
    plan = media.plan
    monkeypatch.setattr(media, "plan", lambda film: plan(film) | {"size": [2, 1]})
    with tempfile.TemporaryDirectory(dir=tmp_path.resolve()) as folder:
        source, dest = Path(folder) / "source", Path(folder) / "stage"
        source.mkdir()
        dest.mkdir(mode=0o700)
        yield source, dest


def _source(source, film):
    edit = media.plan(film)
    forge = film == "Forge"
    expected, frames = {}, {}
    scene = "a" * 64
    for index, shot in enumerate(edit["shots"], 1):
        folder = source / ("Studio/" + shot["name"] if forge else f"Plates/0{index}")
        folder.mkdir(parents=True)
        for frame in range(shot["first"], shot["last"] + 1):
            path = folder / f"{frame:04}.png"
            data = _png(8 if forge else 16, 2, (index * 17 + frame) % 256)
            path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            expected[f"Shots/0{index}/{path.name}"] = digest
            if forge:
                frames[f"{shot['name']}/{path.name}"] = {"sha256": digest}
            else:
                row = {"shot": index, "frame": frame, "sha256": digest, "scene": scene}
                path.with_suffix(".json").write_text(json.dumps(row))
    if forge:
        (source / "Studio/frames.json").write_text(json.dumps({"frames": frames}))
    else:
        (source / "scene.json").write_text(json.dumps({"sha256": scene}))
        (source / "Overlays").mkdir()
        for i in range(277, 361):
            data = _png(8, 6, i % 256)
            (source / f"Overlays/{i:04}.png").write_bytes(data)
            expected[f"Titles/{i:04}.png"] = hashlib.sha256(data).hexdigest()
    audio = source / ("Show" if forge else "Audio")
    audio.mkdir()
    for index, name in enumerate(edit["audio"]):
        data = _wav(24 if forge else 16, edit["frames"] * 2000, forge, index)
        (audio / name).write_bytes(data)
        expected[f"Sound/{name}"] = hashlib.sha256(data).hexdigest()
    return expected


@pytest.mark.parametrize("film,count", [("Forge", 102), ("Iris", 482)])
def test_round_trip_and_independent_verification(stage, film, count):
    source, dest = stage
    expected = _source(source, film)
    assert len(expected) == count
    assert media.transfer(source, dest, film) == expected
    assert {
        p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()
    } == expected.keys()
    (dest / "edit.jsx").write_text("package file")
    assert media.verify(dest, film) == expected
    path = "Shots/01/0001.png"
    (dest / path).write_bytes((dest / "Shots/01/0002.png").read_bytes())
    assert media.verify(dest, film) == expected | {path: expected["Shots/01/0002.png"]}
    for stray in ["Shots/01/extra", "Shots/06", "Sound/.hidden", "Titles"]:
        if stray == "Titles" and film == "Iris":
            stray = "Titles/0276.png"
        (dest / stray).touch()
        with pytest.raises(ValueError):
            media.verify(dest, film)
        (dest / stray).unlink()
    (dest / path).unlink()
    with pytest.raises(ValueError):
        media.verify(dest, film)
    (dest / path).symlink_to(dest / "Shots/01/0002.png")
    with pytest.raises(ValueError):
        media.verify(dest, film)


def test_exclusive_private_stage_and_links(stage):
    source, dest = stage
    _source(source, "Forge")
    with pytest.raises(ValueError):
        media.transfer(source, dest / "missing", "Forge")
    sentinel = dest / "untouched"
    sentinel.write_bytes(b"safe")
    with pytest.raises(ValueError):
        media.transfer(source, dest, "Forge")
    assert sentinel.read_bytes() == b"safe"
    sentinel.unlink()
    dest.chmod(0o755)
    with pytest.raises(ValueError):
        media.transfer(source, dest, "Forge")
    dest.chmod(0o700)
    link = dest.parent / "link"
    link.symlink_to(dest.parent)
    for src, dst in [(link / source.name, dest), (source, link / dest.name)]:
        with pytest.raises(ValueError):
            media.transfer(src, dst, "Forge")
    file = source / "Studio/frames.json"
    real = file.rename(source / "real")
    file.symlink_to(real)
    with pytest.raises(ValueError):
        media.transfer(source, dest, "Forge")
    file.unlink()
    file.hardlink_to(real)
    with pytest.raises(ValueError):
        media.transfer(source, dest, "Forge")
    assert not any(dest.iterdir())


def test_incomplete_source_and_wrong_audio(stage):
    source, dest = stage
    _source(source, "Forge")
    mix = source / "Show/Mix.wav"
    mix.unlink()
    with pytest.raises(ValueError, match="Incomplete"):
        media.transfer(source, dest, "Forge")
    mix.write_bytes(_wav(24, 192000 - 1))
    with pytest.raises(ValueError, match="sample count"):
        media.transfer(source, dest, "Forge")
    assert not (dest / "Sound/Mix.wav").exists()


def test_forge_exact_inventory_and_hash(stage):
    source, dest = stage
    _source(source, "Forge")
    extra = source / "Studio/Survey/00040.PNG"
    extra.touch()
    with pytest.raises(ValueError, match="numbered"):
        media.transfer(source, dest, "Forge")
    extra.unlink()
    receipt = source / "Studio/frames.json"
    original = receipt.read_text()
    receipt.write_text(original.replace("Survey/0001.png", "Survey/0040.png"))
    with pytest.raises(ValueError, match="inventory"):
        media.transfer(source, dest, "Forge")
    receipt.write_text(original)
    (source / "Studio/Survey/0001.png").write_bytes(_png(8, 2))
    with pytest.raises(ValueError, match="SHA-256"):
        media.transfer(source, dest, "Forge")


def test_iris_receipt_identity_and_hash(stage):
    source, dest = stage
    _source(source, "Iris")
    receipt = source / "Plates/01/0001.json"
    row = json.loads(receipt.read_text())
    receipt.unlink()
    with pytest.raises(ValueError, match="Incomplete"):
        media.transfer(source, dest, "Iris")
    for field, bad in [("shot", True), ("frame", 2), ("scene", "b" * 64), ("sha256", "0" * 64)]:
        receipt.write_text(json.dumps(row | {field: bad}))
        with pytest.raises(ValueError, match="Wrong|SHA-256"):
            media.transfer(source, dest, "Iris")


@pytest.mark.parametrize("depth,color", [(8, 2), (16, 2), (8, 6)])
def test_encoded_png_type_and_completeness(depth, color):
    size = (1920, 1080)
    data = _png(depth, color, size=size)
    media._png(data, size, depth, color)
    for bad, dims, bits, kind in [
        (data, (1920, 1081), depth, color),
        (data, size, 24 - depth, color),
        (data, size, depth, 8 - color),
        (data[:-1], size, depth, color),
        (_png(depth, color, truncate=True), (2, 1), depth, color),
        (data[:-16] + bytes(4) + data[-12:], size, depth, color),
    ]:
        with pytest.raises(ValueError):
            media._png(bad, dims, bits, kind)


def test_pcm_clock_and_payload():
    data = _wav(24, 2000)
    media._wav(data, 1, 24)
    for pos, wrong in [(20, 3), (22, 1), (24, 44100), (28, 192000), (32, 4), (34, 16)]:
        changed = bytearray(data)
        struct.pack_into("<I" if pos in (24, 28) else "<H", changed, pos, wrong)
        with pytest.raises(ValueError):
            media._wav(bytes(changed), 1, 24)
    for bad in [data[:-1], _wav(24, 1999), _wav(16, 2000), _wav(24, 2001, True)]:
        with pytest.raises(ValueError):
            media._wav(bad, 1, 24)


def _fake_stage(folder, edit, origin):
    """Never load a USD in pytest. Exercise the bounded wrapper with inert bytes."""
    from experiments.studio_exchange import bundle, poses, stage

    np = pytest.importorskip("numpy")

    folder.mkdir(mode=0o700)
    film = edit["film"]
    count, cuts, names = stage.CONFIG[film]
    n = 24 if film == "Forge" else 174
    header = (
        f"#usda 1.0\n(\n    startTimeCode = 1\n    endTimeCode = {count}\n"
        '    metersPerUnit = 1\n    timeCodesPerSecond = 24\n    upAxis = "Z"\n)\n'
    )
    (folder / "Stage.usda").write_text(header)
    ref = {
        "film": film,
        "fps": 24,
        "raster": edit["size"],
        "first_frame": 1,
        "meters_per_unit": 1,
        "decisions": bundle.decisions(edit),
        "cuts": cuts,
        "cameras": {f"Lens{i:02}": name for i, name in enumerate(names, 1)},
        "parts": {f"Part{i:03}": "plate" for i in range(1, n + 1)},
        "clip_from_world_by_camera": [[] for _ in range(count)],
    }
    (folder / "Reference.json").write_bytes(bundle.json_bytes(ref))
    tab = ["edit,frame,lens,part,vertex,x_m,y_m,z_m,u_px,v_px"]
    for version, times in bundle.decisions(edit).items():
        for frame in range(1, count + 1):
            index = sum(frame >= t for t in times)
            tab.extend(f"{version},{frame},Lens{index:02},Part001,{i},0,0,0,1,1" for i in range(8))
    for name in ["OriginalScene.csv", "ReopenedScene.csv"]:
        (folder / name).write_text("\n".join(tab) + "\n")
    frames = np.broadcast_to(np.eye(4), (count, n, 4, 4))
    for name in ("OriginalPoses.csv", "ReopenedPoses.csv"):
        poses.write(folder / name, frames)
    row = {k: 0 for k in stage.LIMITS} | {"passed": True, "min_landmarks": 8}
    report = {key: stage.digest(folder / name) for name, key in bundle.STAGE.items()}
    report.update(
        poses=poses.check(film, folder / "OriginalPoses.csv", folder / "ReopenedPoses.csv"),
        source=origin,
        film=film,
        passed=True,
        frames=count,
        cuts=cuts,
        cameras=names,
        parts=n,
        rigid_mesh_checks=2 * count * n,
        limits=stage.LIMITS,
        edits=dict.fromkeys(bundle.decisions(edit), row),
    )
    (folder / bundle.CERT).write_bytes(bundle.json_bytes(report))
    return stage.digest(folder / bundle.CERT)


def test_complete_package_preserves_media_and_rejects_changes(stage):
    from experiments.studio_exchange import bundle, layers

    source, scratch = stage
    film = "Forge"
    expected = _source(source, film)
    (source / "Studio/Forge-Studio.blend").write_bytes(b"source")
    approved = layers.capture(film, source)
    origin = hashlib.sha256(b"source").hexdigest()
    receipt = source / "Studio/frames.json"
    receipt.write_text(json.dumps(json.loads(receipt.read_text()) | {"identity": origin}))
    scene = scratch / "exchange"
    stage_hash = _fake_stage(scene, media.plan(film), origin)
    dest = scratch / "export"
    with pytest.raises(ValueError, match="stage receipt"):
        bundle.create(film, source, scene, dest, "1" * 64, approved)
    assert not dest.exists()
    with pytest.raises(ValueError, match="approved layers"):
        bundle.create(film, source, scene, dest, stage_hash, "2" * 64)
    assert not dest.exists()
    result = bundle.create(film, source, scene, dest, stage_hash, approved)
    assert result["layers_sha256"] == approved
    assert result["passed"] and result["source"] == origin
    assert (result["media"], result["files"]) == (102, 112)
    with pytest.raises(FileExistsError):
        bundle.create(film, source, scene, dest, stage_hash, approved)
    moved = dest.rename(scratch / "new location")
    checksum = result["manifest_sha256"]
    assert bundle.verify(film, moved, checksum) == result
    manifest = json.loads((moved / bundle.LABEL).read_text())
    assert all(manifest[p] == sha for p, sha in expected.items())
    assert not (moved / "Edit.jsx").read_bytes().count(b"/*__LAYOUT__*/")
    with pytest.raises(ValueError, match="receipt"):
        bundle.verify(film, moved, "0" * 64)
    for name in (
        "Shots/01/0039.png",
        "Sound/Mesh.wav",
        "Stage/Stage.usda",
        "Stage/ReopenedPoses.csv",
        "ShotMap.csv",
        "Edit.jsx",
    ):
        path = moved / name
        old = path.read_bytes()
        path.write_bytes(old + b"\n")
        with pytest.raises(ValueError, match="modified"):
            bundle.verify(film, moved, checksum)
        path.write_bytes(old)
    extra = moved / "Unexpected"
    extra.mkdir()
    with pytest.raises(ValueError, match="contents"):
        bundle.verify(film, moved, checksum)
    extra.rmdir()
    jsx = moved / "Edit.jsx"
    jsx.write_bytes(jsx.read_bytes() + b"\n")
    manifest["Edit.jsx"] = bundle.digest(jsx)
    index = moved / bundle.LABEL
    index.write_bytes(bundle.json_bytes(manifest))
    with pytest.raises(ValueError, match="noncanonical"):
        bundle.verify(film, moved, bundle.digest(index))


@pytest.mark.parametrize("film", ["Forge", "Iris"])
def test_sound_and_title_names_bound_before_packaging(stage, film):
    from experiments.studio_exchange import layers

    source, _ = stage
    _source(source, film)
    approved = layers.capture(film, source)
    tracks = media.plan(film)["audio"]
    folder = source / ("Show" if film == "Forge" else "Audio")
    a, b = [folder / track for track in tracks[1:3]]
    one, two = a.read_bytes(), b.read_bytes()
    a.write_bytes(two)
    b.write_bytes(one)
    with pytest.raises(ValueError, match="approved layers"):
        layers.check(film, source, approved)
    a.write_bytes(one)
    b.write_bytes(two)
    layers.check(film, source, approved)
    if film == "Iris":
        (source / "Overlays/0310.png").write_bytes(_png(8, 6, 0))
        with pytest.raises(ValueError, match="approved layers"):
            layers.check(film, source, approved)
