"""Synthetic private shot 02 fixtures. Never load a production project."""

import hashlib
import json
import shutil
import sys
import tempfile
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from experiments.iris import ramp_take as ramp


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revise(path, **changes):
    doc = json.loads(path.read_text())
    path.write_text(json.dumps({**doc, **changes}))


def png(frame, *, compression=1, depth=np.uint16):
    pixels = np.full((180, 320, 3), frame * 200, dtype=np.uint16)
    pixels[:, :80, :] += 3000
    ok, data = cv2.imencode(
        ".png", pixels.astype(depth), [cv2.IMWRITE_PNG_COMPRESSION, compression]
    )
    assert ok
    return data.tobytes()


def project(root, owner=None):
    folder = root / "Plates/02"
    folder.mkdir(parents=True)
    scene = b"synthetic ramp" if owner else b"synthetic original"
    (root / "Scene.blend").write_bytes(scene)
    meta = {
        "sha256": digest(scene),
        "width": 320,
        "samples": 144,
        "gain": 0.012,
        "blender": "fixture",
        "objects": 42,
        "sources": {"scene.py": digest(b"test")},
    }
    if owner:
        meta["owner"] = owner
    (root / "scene.json").write_text(json.dumps(meta))
    for frame in range(71, 109) if owner else range(61, 133):
        image = png(frame + (60 if owner else 0))
        row = {
            "frame": frame,
            "shot": 2,
            "sha256": digest(image),
            "scene": meta["sha256"],
            "hardware": "synthetic device",
            "seconds": 1.25 if owner else 2,
        }
        (folder / f"{frame:04}.png").write_bytes(image)
        (folder / f"{frame:04}.json").write_text(json.dumps(row))
    return meta["sha256"]


@pytest.fixture(scope="module")
def template():
    with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
        root = Path(tmp).resolve()
        owner = project(root / "control")
        project(root / "variant", owner)
        (root / "control/Audio").mkdir()
        with wave.open(str(root / "control/Audio/Mix.wav"), "wb") as out:
            out.setparams((2, 2, 48000, 0, "NONE", "NONE"))
            index = np.arange(720000)
            out.writeframes(
                np.column_stack([index % 251, index // 251 % 239]).astype("<i2").tobytes()
            )
        yield root


@pytest.fixture
def job(template):
    with tempfile.TemporaryDirectory(dir=template.parent) as tmp:
        root = Path(tmp)
        shutil.copytree(template, root, dirs_exist_ok=True)
        yield root / "control", root / "variant", root / "output"


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_cli_both_real_deliveries(job, monkeypatch, capsys):
    original, alternate, dest = job
    for frame in (60, 133):
        (original / f"Plates/02/{frame:04}.png").write_bytes(b"unused handle")
    saved = ramp._inventory(original, alternate)
    assert len(saved) == 225
    monkeypatch.setattr(sys, "argv", ["ramp_take", *map(str, job)])
    ramp.main()
    text = (dest / "proof.json").read_text()
    assert str(dest.parent) not in text + capsys.readouterr().out
    proof = json.loads(text)
    assert proof["frames"] == proof["restored_frames"] == 72
    assert proof["duration_seconds"] == 3 and proof["fps"] == 24
    assert proof["changed"] == proof["replaced"] == list(range(71, 109))
    assert proof["changed_count"] == proof["replaced_count"] == 38
    assert len(proof["alternate"]["receipts"]) == 38
    assert len(proof["original"]["receipts"]) == 72
    assert proof["rerender_seconds"] == 47.5 and proof["original"]["seconds"] == 144
    assert proof["hardware_consistent"] and proof["sources_preserved"]
    assert saved == ramp._inventory(original, alternate)
    assert proof["sample_rate"] == 48000 and proof["lost_samples"] == 0
    with (
        wave.open(str(original / "Audio/Mix.wav")) as full,
        wave.open(str(dest / "Mix.wav")) as mix,
    ):
        full.setpos(120000)
        pcm = full.readframes(144000)
        assert mix.readframes(144001) == pcm and digest(pcm) == proof["pcm_sha256"]
    for name in ("Original", "Retimed"):
        folder = dest / name
        report = json.loads((folder / "Delivery/delivery.json").read_text())
        assert report["samples_per_channel"] == proof["samples_per_channel"] == 144000
        assert report["pcm_sha256"] == digest(pcm)
        assert report["files"]["Master.mov"]["pcm_exact"]
        assert report["files"]["Iris.mp4"]["stream_replay"]
        export = proof["deliveries"][name]
        assert export["aac_decoded_samples"] - export["aac_padding_samples"] == 144000
        assert export["receipt_sha256"] == ramp.sha(folder / "Delivery/delivery.json")
        assert ramp.sha(folder / "Delivery/Iris.mp4") == proof["deliveries"][name]["mp4_sha256"]
        assert len(list((folder / "Pictures").iterdir())) == 72
        for i, f in enumerate(range(61, 133), 1):
            take = alternate if name == "Retimed" and 71 <= f <= 108 else original
            assert (
                ramp.sha(folder / "Pictures" / f"{i:04}.png")
                == saved[take / f"Plates/02/{f:04}.png"]
            )


def test_cli_errors_keep_paths_private(job, monkeypatch, capsys):
    (job[0] / "Plates/02/0061.json").unlink()
    monkeypatch.setattr(sys, "argv", ["ramp_take", *map(str, job)])
    with pytest.raises(SystemExit) as exc:
        ramp.main()
    assert exc.value.code == 2
    assert str(job[0]) not in capsys.readouterr().err
    assert not job[2].exists()


def test_replacement_with_identical_pixels_is_not_a_change(job):
    original, alternate, dest = job
    frame = alternate / "Plates/02/0071.png"
    frame.write_bytes(png(71, compression=9))
    assert ramp.sha(frame) != ramp.sha(original / "Plates/02/0071.png")
    revise(frame.with_suffix(".json"), sha256=ramp.sha(frame))
    inventory = ramp._inventory(original, alternate)
    assert ramp._pictures(dest, original, alternate, inventory, (320, 180)) == list(range(72, 109))


@pytest.mark.parametrize(
    "key", ("width", "gain", "samples", "objects", "blender", "sources", "owner", "sha256")
)
def test_mismatched_scene(job, key):
    _, alternate, dest = job
    revise(alternate / "scene.json", **{key: "changed"})
    with pytest.raises(ValueError, match="scene|changed"):
        ramp.run(*job)
    assert not dest.exists()


@pytest.mark.parametrize(
    "root,frame,key,value",
    [
        (0, 61, "scene", "other"),
        (0, 132, "frame", 131),
        (0, 88, "sha256", "wrong"),
        (1, 71, "shot", 3),
        (1, 108, "scene", "wrong"),
        (1, 90, "seconds", -1),
        (1, 82, "seconds", float("nan")),
        (0, 112, "hardware", ""),
        (1, 72, "hardware", "different"),
    ],
)
def test_invalid_receipt(job, root, frame, key, value):
    revise(job[root] / f"Plates/02/{frame:04}.json", **{key: value})
    with pytest.raises(ValueError, match="receipt|exposure|device|hardware"):
        ramp.run(*job)
    assert not job[2].exists()


@pytest.mark.parametrize("root", [0, 1])
def test_reject_8bit_even_with_updated_receipt(job, root):
    path = job[root] / "Plates/02/0071.png"
    path.write_bytes(png(71, depth=np.uint8))
    revise(path.with_suffix(".json"), sha256=ramp.sha(path))
    with pytest.raises(ValueError, match="RGB16"):
        ramp.run(*job)
    assert not job[2].exists()


@pytest.mark.parametrize("missing", [False, True])
def test_exact_alternate_frame_set(job, missing):
    folder = job[1] / "Plates/02"
    if missing:
        (folder / "0108.json").unlink()
    else:
        (folder / "0109.png").write_bytes(png(109))
    with pytest.raises(ValueError, match="exactly"):
        ramp.run(*job)
    assert not job[2].exists()


@pytest.mark.parametrize(
    "root,source,hardlink",
    [
        (0, "Scene.blend", False),
        (0, "Audio", False),
        (0, "Audio/Mix.wav", True),
        (0, "Plates/02/0061.png", False),
        (1, "Plates/02", False),
        (1, "Plates/02/0108.json", True),
        (1, "scene.json", False),
    ],
)
def test_linked_source(job, root, source, hardlink):
    path = job[root] / source
    target = job[2].parent / "target"
    if hardlink:
        target.hardlink_to(path)
    else:
        path.rename(target)
        path.symlink_to(target)
    with pytest.raises(ValueError, match="linked"):
        ramp.run(*job)
    assert not job[2].exists()


def test_output_boundaries(job):
    original, alternate, dest = job
    for root in (original, alternate):
        with pytest.raises(ValueError, match="inside"):
            ramp.run(original, alternate, root / "Plates/result")
    alias = dest.parent / "alias"
    alias.symlink_to(dest.parent)
    with pytest.raises(ValueError, match="linked"):
        ramp.run(original, alternate, alias / "result")
    dest.symlink_to(dest.parent / "missing")
    with pytest.raises(FileExistsError):
        ramp.run(*job)
    assert dest.is_symlink()
    dest.unlink()
    dest.mkdir()
    with pytest.raises(FileExistsError):
        ramp.run(*job)
    assert not list(dest.iterdir())


def test_different_devices_between_internally_consistent_takes(job):
    for frame in range(71, 109):
        revise(job[1] / f"Plates/02/{frame:04}.json", hardware="other fixture")
    with pytest.raises(ValueError, match="mixed render hardware"):
        ramp.run(*job)
    assert not job[2].exists()


def test_shift_by_one_sample_is_rejected(job, monkeypatch):
    source = job[0] / "Audio/Mix.wav"
    clip = ramp.operator_check.clip

    def shifted(src, dst):
        clip(src, dst)
        with wave.open(str(dst)) as wav:
            data = wav.readframes(144000)
        with wave.open(str(dst), "wb") as out:
            out.setparams((2, 2, 48000, 0, "NONE", "NONE"))
            out.writeframes(data[4:] + data[:4])

    monkeypatch.setattr(ramp.operator_check, "clip", shifted)
    with pytest.raises(ValueError, match="incorrect soundtrack"):
        ramp._audio(source, job[2])


def test_truncated_mix_after_excerpt(job):
    path = job[0] / "Audio/Mix.wav"
    with path.open("r+b") as stream:
        stream.truncate(path.stat().st_size - 4)
    with pytest.raises(ValueError, match="truncated source"):
        ramp.run(*job)
    assert not job[2].exists()


def fake_delivery(pictures, mix, archive, *, count, size):
    archive.mkdir()
    files = {}
    for name in ("Iris.mp4", "Master.mov"):
        data = name.encode()
        (archive / name).write_bytes(data)
        files[name] = {"sha256": digest(data), "stream_replay": True, "decoded_samples": 144000}
    files["Master.mov"]["pcm_exact"] = True
    files["Iris.mp4"]["padding_samples"] = 0
    with wave.open(str(mix)) as wav:
        report = {
            "frames": count,
            "size": list(size),
            "fps": 24,
            "sample_rate": 48000,
            "samples_per_channel": 144000,
            "pcm_sha256": digest(wav.readframes(144000)),
            "files": files,
        }
    (archive / "delivery.json").write_text(json.dumps(report))
    return report


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("source", "source drift"),
        ("receipt", "receipt drift"),
        ("archive", "stream drift"),
        ("picture", "conform drift"),
        ("clip", "clip drift"),
        ("short", "lost audio"),
        ("race", "exists"),
    ],
)
def test_failure_during_second_export_is_atomic(job, monkeypatch, fault, reason):
    original, alternate, dest = job

    def expose(pictures, mix, archive, **kwargs):
        result = fake_delivery(pictures, mix, archive, **kwargs)
        if archive.parent.name == "Retimed":
            control = archive.parent.parent / "Original"
            if fault == "race":
                dest.mkdir()
            elif fault == "short":
                result["files"]["Iris.mp4"]["decoded_samples"] -= 1
                (archive / "delivery.json").write_text(json.dumps(result))
            else:
                target = {
                    "source": original / "Plates/02/0090.json",
                    "receipt": control / "Delivery/delivery.json",
                    "archive": control / "Delivery/Iris.mp4",
                    "picture": control / "Pictures/0030.png",
                    "clip": mix,
                }[fault]
                target.write_bytes(b"{}")
        return result

    monkeypatch.setattr(ramp.delivery, "deliver", expose)
    with pytest.raises((ValueError, FileExistsError), match=reason):
        ramp.run(original, alternate, dest)
    assert not list(dest.parent.glob(".ramp-*"))
    if fault == "race":
        assert dest.is_dir() and not list(dest.iterdir())
    else:
        assert not dest.exists()
