"""Small synthetic IRIS trees. Blender and movie codecs never run here."""

import hashlib
import json
import shutil
import tempfile
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from experiments.iris import candidate, delivery, direct, edit, finish, ramp

SIZE = (32, 18)
CUT = (59, 135, 205, 279)
EDITS = [59, 60, 133, 134, 277, 278]


@pytest.fixture
def roots():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        original, alternate, dest = [Path(tmp) / name for name in ("original", "alternate", "out")]
        for root in (original, alternate):
            root.mkdir()
            (root / "Scene.blend").write_bytes(root.name.encode())
        owner = finish.sha(original / "Scene.blend")
        scene = finish.sha(alternate / "Scene.blend")
        control = {
            "width": 1920,
            "samples": 144,
            "gain": 0.012,
            "objects": 5,
            "blender": "test",
            "sha256": owner,
            "sources": {
                n: finish.sha(finish.HERE / n)
                for n in ("scene.py", "barrel.py", "diaphragm.py", "closeup.csv")
            },
        }
        ramp.write(original / "scene.json", control)
        ramp.write(
            alternate / "scene.json",
            dict(
                control,
                owner=owner,
                sha256=scene,
                map="a" * 64,
                planner=finish.sha(Path(ramp.__file__)),
            ),
        )
        ramp.write(alternate / "ramp.json", {"owner": owner, "scene": scene, "map": "a" * 64})
        (alternate / "Plates/02").mkdir(parents=True)
        for f in range(71, 109):
            _expose(alternate, scene, 2, f, alternate=True)
        yield original, alternate, dest


def _plate(shot, f, alternate=False):
    # Both endpoints have fresh receipts but identical pixels. Interior changes are sub-8-bit.
    code = shot * 8000 + f * 5 + int(alternate and 71 < f < 108)
    return np.full((*SIZE[::-1], 3), code, dtype=np.uint16)


def _expose(root, scene, shot, f, *, alternate=False):
    path = root / f"Plates/{shot:02}/{f:04}.png"
    assert cv2.imwrite(str(path), _plate(shot, f, alternate))
    ramp.write(
        path.with_suffix(".json"),
        {
            "shot": shot,
            "frame": f,
            "scene": scene,
            "sha256": finish.sha(path),
            "seconds": 0.25,
            "hardware": "CPU",
        },
    )


def _layer():
    return np.full((*SIZE[::-1], 4), (20, 40, 60, 127), dtype=np.uint8)


def _sequence(folder, cut, *, probe=False):
    folder.mkdir(parents=True)
    pixels = []
    for f in finish.FRAMES:
        plate = _plate(finish.pick(f, cut), f, probe)
        if f >= 277:
            plate = finish.composite(plate, _layer())
        pixels.append(hashlib.sha256(plate).hexdigest())
        if probe:
            plate = ((plate.astype(np.uint32) + 128) // 257).astype(np.uint8)
        assert cv2.imwrite(str(folder / f"{f:04}.png"), plate)
    return hashlib.sha256("".join(pixels).encode()).hexdigest()


def _movies(folder):
    folder.mkdir()
    files = {}
    for name in ("Iris.mp4", "Master.mov"):
        (folder / name).write_bytes(name.encode())
        files[name] = {"sha256": finish.sha(folder / name)}
    row = {"files": files, "pcm_sha256": hashlib.sha256(bytes(edit.SAMPLES * 4)).hexdigest()}
    ramp.write(folder / "delivery.json", row)
    return row


def _production(root):
    audio = root / "Audio"
    audio.mkdir()
    stems = [name + ".wav" for name in ("Air", "Blades", "Mount", "Focus", "Contacts")]
    ramp.write(audio / "sound.json", {"stems": stems})
    for name in [*stems, "Mix.wav"]:
        with wave.open(str(audio / name), "wb") as stream:
            stream.setparams((2, 2, 48000, 0, "NONE", ""))
            stream.writeframes(bytes(edit.SAMPLES * 4))
    scene = finish.sha(root / "Scene.blend")
    for shot, (folder, _, first, stop, _, _) in enumerate(edit.layout(61), 1):
        (root / folder).mkdir(parents=True)
        for f in range(first, stop):
            if folder == edit.TITLE:
                assert cv2.imwrite(str(root / folder / f"{f:04}.png"), _layer())
            else:
                _expose(root, scene, shot, f)

    takes, deliveries = [], {}
    for name, cut in finish.TAKES:
        project = root / (name + ".blend")
        project.write_bytes(name.encode())
        if name != "Undo":
            folder = root / "Screen" / name
            pixels = _sequence(folder / "Pictures", cut)
            deliveries[name] = _movies(folder / "Delivery")
            digest = finish.picture_digest(folder / "Pictures")
            if name == "Cut":
                base = pixels
        else:
            digest = takes[0]["picture_files"]
        takes.append(
            {
                "name": name,
                "cut": cut,
                "project": finish.sha(project),
                "picture_files": digest,
                "mix": {"pcm_sha256": finish.sha(audio / "Mix.wav")},
            }
        )
    ramp.write(
        root / "Screen/production.json",
        {
            "media": edit.media(root)[2],
            "exposures": finish.plates(root),
            "takes": takes,
            "rig": {"passed": True, "sha256": scene},
            "deliveries": deliveries,
            "comparison": {"lossless": {"sha256": [base]}},
        },
    )
    note = root / "Note"
    _sequence(note / "Pictures", CUT)
    shutil.copyfile(audio / "Mix.wav", note / "Mix.wav")
    receipt = note / "Recut.json"
    ramp.write(
        receipt,
        {
            "schema": "leonardo-recut/1",
            "starts": [1, *CUT],
            "before": direct.APPROVED,
            "approved": direct.APPROVED,
            "mix": finish.sha(note / "Mix.wav"),
            "pictures": {p.name: finish.sha(p) for p in (note / "Pictures").iterdir()},
        },
    )
    return finish.sha(receipt)


@pytest.fixture
def production(roots, monkeypatch):
    def editor(program, script, mode, job, *args):
        assert program == "synthetic" and script == "edit.py"
        assert args[:4] == ("--name", "Candidate", "--cut", "59,135,205,279")
        if mode == "build":
            (job / "Candidate.blend").write_bytes(b"synthetic edit")
        else:
            assert mode == "verify" and args[4:] == ("--probe", args[5], "--all-frames")
            _sequence(args[5], CUT, probe=True)
            shutil.copyfile(job / "Audio/Mix.wav", args[5] / "Editor.wav")

    def export(pictures, mix, archive, *, size):
        assert not list(archive.parent.parent.glob("*/Probe"))
        assert pictures == archive.parent / "Pictures" and size == SIZE
        assert mix == archive.parent / "Audio/Mix.wav"
        return _movies(archive)

    def verify(pictures, mix, archive, *, size):
        return json.loads((archive / "delivery.json").read_bytes())

    monkeypatch.setattr(candidate, "SIZE", SIZE)
    monkeypatch.setattr(finish, "blender", editor)
    monkeypatch.setattr(delivery, "deliver", export)
    monkeypatch.setattr(delivery, "verify", verify)
    original, alternate, dest = roots
    return original, alternate, _production(original), dest


def test_build_relocate_and_verify(production):
    original, alternate, receipt, dest = production
    row = candidate.run(*production, "synthetic")
    assert dest.stat().st_mode & 0o777 == 0o700
    assert row["replaced"] == list(range(71, 109))
    assert row["alternate"]["seconds"] == 9.5
    assert row["comparison"]["vs_note"] == list(range(72, 108))
    assert row["comparison"]["vs_cut"] == sorted([*EDITS, *range(72, 108)])
    assert row["mix"]["max_pcm_delta"] == row["editor_rgb8_max_delta"] == 0
    assert len(list((dest / "Plates").glob("*/*.png"))) == 392
    assert not (dest / "Scene.blend").exists() and not list((dest / "Plates").glob("*/*.json"))
    assert str(dest.parent) not in (dest / "report.json").read_text()
    with pytest.raises(FileExistsError):
        candidate.run(*production, "synthetic")
    moved = dest.rename(dest.with_name("moved"))
    assert candidate.run(original, alternate, receipt, moved, "synthetic", check=True) == row
    project = moved / "Candidate.blend"
    saved = project.read_bytes()
    project.write_bytes(b"changed edit")
    with pytest.raises(ValueError, match="project drift"):
        candidate.run(original, alternate, receipt, moved, "synthetic", check=True)
    project.write_bytes(saved)
    # Plate 01/64 is outside this edit. The saved project must still own the right handle.
    shutil.copyfile(moved / "Plates/01/0063.png", moved / "Plates/01/0064.png")
    with pytest.raises(ValueError, match="changed layer"):
        candidate.run(original, alternate, receipt, moved, "synthetic", check=True)


def test_motion_mix_is_an_explicit_alternative(production, monkeypatch):
    from experiments.iris import follow

    source, variant, _, dest = production
    pcm = np.zeros((720_000, 2), dtype="<i2")
    pcm[144_123] = (713, 721)
    digest = hashlib.sha256(pcm).hexdigest()

    def audition(original, alternate, identity, program, temp):
        assert original == source and alternate == variant and program == "synthetic"
        assert identity == finish.sha(variant / "Scene.blend")
        (temp / "Audio").mkdir()
        for name in ("Focus.wav", "Mix.wav"):
            with wave.open(str(temp / "Audio" / name), "wb") as wav:
                wav.setparams((2, 2, 48_000, 0, "NONE", ""))
                wav.writeframes(pcm.tobytes())
        return {"mix_file": finish.sha(temp / "Audio/Mix.wav"), "pcm": digest}

    def export(_pictures, mix, archive, *, size):
        assert np.array_equal(pcm, finish.pcm(mix))
        result = _movies(archive)
        result["pcm_sha256"] = digest
        (archive / "delivery.json").write_text(json.dumps(result))
        return result

    monkeypatch.setattr(follow, "audition", audition)
    monkeypatch.setattr(delivery, "deliver", export)
    result = candidate.run(*production, "synthetic", follow=True)
    assert result["audition"]["pcm"] == result["delivery"]["pcm_sha256"] == digest
    assert not finish.pcm(source / "Audio/Mix.wav").any()
    assert np.array_equal(finish.pcm(dest / "Audio/Focus.wav"), pcm)
    assert candidate.run(*production, "synthetic", check=True, follow=True) == result
    with pytest.raises(ValueError, match="changed layer"):
        candidate.run(*production, "synthetic", check=True)


def test_rebound_wrong_note_picture_is_not_a_reference(production):
    original, alternate, _, dest = production
    note = original / "Note"
    picture = note / "Pictures/0075.png"
    shutil.copyfile(alternate / "Plates/02/0075.png", picture)
    receipt = note / "Recut.json"
    row = json.loads(receipt.read_bytes())
    row["pictures"][picture.name] = finish.sha(picture)
    receipt.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="wrong Note picture 75"):
        candidate.run(original, alternate, finish.sha(receipt), dest, "synthetic")
    assert not dest.exists()


@pytest.mark.parametrize("field", ["owner", "planner", "map", "gain", "sha256"])
def test_ramp_scene_binding(roots, field):
    original, alternate, _ = roots
    path = alternate / "scene.json"
    data = json.loads(path.read_bytes())
    data[field] = "f" * 64
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="ramp"):
        candidate._alternate(original, alternate)


def test_exposure_binding_and_scope(roots):
    original, alternate, _ = roots
    folder = alternate / "Plates/02"
    shutil.copyfile(folder / "0072.json", folder / "0071.json")
    with pytest.raises(ValueError, match="exposure 71"):
        candidate._alternate(original, alternate)
    (folder / "0109.png").write_bytes(b"extra")
    with pytest.raises(ValueError, match="only the 38"):
        candidate._alternate(original, alternate)


def test_disjoint_trees(roots):
    original, alternate, dest = roots
    for root in (original, alternate):
        with pytest.raises(ValueError, match="separate"):
            candidate._locations(original, alternate, root / "inside", False)
    sibling = dest.with_name("other")
    sibling.mkdir()
    dest.symlink_to(sibling, target_is_directory=True)
    with pytest.raises(ValueError, match="real directories"):
        candidate._locations(original, alternate, dest, True)


def test_changed_source_receipt_blocks_publication(production, monkeypatch):
    original, _, _, dest = production
    export = delivery.deliver

    def change_receipt(*args, **kwargs):
        movies = export(*args, **kwargs)
        # This edit leaves both the PNG and finish.plates' timing summaries unchanged.
        handle = original / "Plates/01/0064.json"
        row = json.loads(handle.read_bytes())
        row["hardware"] = "changed"
        handle.write_text(json.dumps(row))
        return movies

    monkeypatch.setattr(delivery, "deliver", change_receipt)
    with pytest.raises(ValueError, match="sources changed"):
        candidate.run(*production, "synthetic")
    assert not dest.exists()


def test_original_mix_and_six_frame_direction(production):
    original, _, receipt, _ = production
    with pytest.raises(ValueError, match="delivery mix"):
        candidate._movies(original / "Screen/Cut", SIZE, "0" * 64, check=True)
    note = original / "Note/Recut.json"
    row = json.loads(note.read_bytes())
    row["starts"][1] += 1
    note.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="wrong recut receipt"):
        candidate._production(original, receipt)
    with pytest.raises(ValueError, match="six-frame"):
        candidate._production(original, finish.sha(note))
