"""Trusted synthetic control rolls, no project files, application or network."""

import hashlib
import importlib
import json
import math
import os
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
direct = importlib.import_module("experiments.match_cut.direct")
roll = importlib.import_module("experiments.match_cut.roll")
finish = importlib.import_module("experiments.match_cut.finish")
shoot = importlib.import_module("experiments.match_cut.shoot")
plate = importlib.import_module("experiments.contact_film.plate")
stock = importlib.import_module("experiments.contact_film.stock")
CUES = [
    [28, "press"],
    [65, "release"],
    [103, "press"],
    [106, "release"],
    [120, "press"],
    [123, "release"],
]


@pytest.mark.parametrize(
    "args",
    [
        ["--verify"],
        ["--verify", "--owner", ""],
        ["--owner", ""],
        ["--owner", " "],
        ["--verify", "--owner", "a" * 63],
        ["--owner", "g" * 64],
    ],
)
def test_reject_missing_or_bad_owner_before_io(tmp_path, monkeypatch, args):
    for name in ("create", "reopen", "shoot"):
        monkeypatch.setattr(shoot, name, lambda *a: pytest.fail("unexpected camera operation"))
    dest = tmp_path / "missing"
    with pytest.raises(SystemExit) as stop:
        shoot.main([str(dest), *args])
    assert stop.value.code == 2
    assert list(tmp_path.iterdir()) == []


def test_verify_uses_external_receipt_only(tmp_path, monkeypatch, capsys):
    pin = "ab" * 32
    calls = []
    monkeypatch.setattr(shoot, "reopen", lambda *a: calls.append(a))
    for name in ("create", "shoot"):
        monkeypatch.setattr(shoot, name, lambda *a: pytest.fail("unexpected write"))
    shoot.main([str(tmp_path), "--verify", "--owner", pin])
    assert calls == [(tmp_path, pin)]
    assert capsys.readouterr().out == f"VERIFIED {pin}\n"


@pytest.mark.parametrize(
    "name,n,pairs",
    [("Before", 169, [59, 105, 143, 146, 160, 163]), ("After", 129, [28, 65, 103, 106, 120, 123])],
)
def test_edit_and_audio(name, n, pairs, tmp_path):
    shots = direct.edit(name)
    assert len(shots) == n and len(set(shots)) == n
    truth = [("Live", i) for i in range(1, 130)]
    if name == "After":
        truth[31:58] = [("Detail", i) for i in range(1, 28)]
    else:
        truth[27:27] = [("Detail", i) for i in range(5, 45)]
    assert shots == truth
    assert direct.cues(name, CUES) == list(zip(pairs, ["press", "release"] * 3, strict=True))
    root = tmp_path.resolve()
    pin = finish.audio(root, name, CUES, True)
    samples = finish.cut.pcm(root / "Audio/Mix.wav", n * 2000)
    assert (
        hashlib.sha256(samples.astype("<i2").tobytes()).hexdigest()
        == pin
        == finish.audio(root, name, CUES, False)
    )
    wire = root / "Audio/Stems/skin.wav"
    data = bytearray(wire.read_bytes())
    data[-3] ^= 1
    wire.write_bytes(data)
    with pytest.raises(ValueError, match="changed audio"):
        finish.audio(root, name, CUES, False)


@pytest.mark.parametrize("index", range(6))
def test_first_and_last_contact_are_required(index):
    for label in ("Before", "After"):
        with pytest.raises(ValueError):
            direct.cues(label, CUES[:index] + CUES[index + 1 :])
        with pytest.raises(ValueError):
            direct.cues(
                label, CUES[:index] + [[CUES[index][0] + 1, CUES[index][1]]] + CUES[index + 1 :]
            )
    with pytest.raises(ValueError):
        direct.edit("unknown")


def test_continuous_physical_projection():
    # Recover the horizontal gate and elevation from the actual lens vector.
    previous = None
    for t in np.arange(0.75, 27.26, 0.125):
        (x, y, z), eye, angle, _ = direct.movement(t)
        gate = 36 * math.dist((x, y, z), (0, 0, 1.38)) / 85
        assert (
            15 < gate < 28 and 18 - 1 < math.degrees(math.asin((z - 1.38) * 36 / (85 * gate))) < 46
        )
        assert 0.88 < angle < 1.1
        assert np.isfinite(eye).all() and 1050 < eye[0] < 1425 and 530 < eye[1] < 650
        if previous is not None:
            assert math.dist(eye, previous) < 5.5
        previous = eye
    assert direct.movement(1)[1] == pytest.approx((1416, 638))
    assert direct.movement(27)[1] == pytest.approx((1419, 638))


@pytest.mark.parametrize("t", [-2.1, 31, float("nan"), float("inf"), -1e300])
def test_reject_unknown_pose(t):
    with pytest.raises(ValueError):
        direct.movement(t)


def manifest(tmp_path):
    root = tmp_path.resolve() / "Exposure"
    (root / "Pictures").mkdir(parents=True)
    camera = root / "Detail.blend"
    camera.write_bytes(b"simulation")
    projection = []
    for i in range(1, 28):
        _, eye, stroke, _ = direct.movement(i)
        projection.append({"f": i, "eye": list(eye), "angle": -9 + stroke * 29})
    q = {
        "blender": "synthetic",
        "project": plate.digest(camera),
        "count": 1,
        "samples": 32,
        "width": 1920,
        "projection": projection,
        "code": roll.detail_sources(),
    }
    plate.write(root / "take.json", q)
    return root, plate.digest(root / "take.json")


def replace_record(path, key, value):
    record = plate.read(path)
    record[key] = value
    path.write_bytes(plate.canonical(record))


@pytest.fixture
def reel(tmp_path):
    # Tiny unique header stubs exercise the ledger. Native decode is separate.
    root, owner = manifest(tmp_path)
    header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">IIBB", 1920, 1080, 16, 2)
    fingerprint = hashlib.sha256()
    for frame in range(1, 28):
        image = root / f"Pictures/{frame:04}.png"
        image.write_bytes(header + bytes([frame]))
        row = image.with_suffix(".json")
        plate.write(
            row,
            {
                "image": plate.digest(image),
                "frame": frame,
                "take": owner,
                "seconds": 2,
                "device": "fake",
            },
        )
        fingerprint.update(bytes.fromhex(plate.digest(row)))
    return root, owner, fingerprint.hexdigest()


def test_detail_owner(reel):
    root, owner, pin = reel
    assert roll.measure(root, owner, "After", pin) == {
        "scene": owner,
        "receipts": pin,
        "hardware": "fake",
        "count": 27,
        "width": 1920,
        "samples": 32,
        "seconds": 54,
    }
    for args in [
        (root, owner, "After", None),
        (root, owner, "Other", pin),
        (root, "e" * 64, "After", pin),
        (root, owner, "After", "b" * 64),
    ]:
        with pytest.raises(ValueError):
            roll.measure(*args)


@pytest.mark.parametrize(
    "key,bad",
    [
        ("device", ""),
        ("device", "other"),
        ("frame", 18),
        ("take", "0" * 64),
        ("seconds", False),
        ("seconds", 0),
        ("image", "4" * 64),
        ("silent", 1),
    ],
)
def test_bad_exposure(reel, key, bad):
    root, owner, _pin = reel
    replace_record(root / "Pictures/0019.json", key, bad)
    with pytest.raises(ValueError):
        roll.review(root, owner)


@pytest.mark.parametrize(
    "key,bad",
    [
        ("blender", ""),
        ("samples", True),
        ("samples", 513),
        ("count", -1),
        ("width", 640),
        ("width", 1920.0),
        ("code", {}),
        ("project", ""),
        ("projection", []),
    ],
)
def test_wrong_detail_source(reel, key, bad):
    root, _, _ = reel
    note = root / "take.json"
    replace_record(note, key, bad)
    with pytest.raises(ValueError):
        roll.identify(root, plate.digest(note))


@pytest.mark.parametrize("key,bad", [("eye", [0, 0]), ("angle", 90), ("f", False)])
def test_owner_pose(reel, key, bad):
    root, _, _ = reel
    note = root / "take.json"
    data = plate.read(note)
    data["projection"][14][key] = bad
    note.write_bytes(plate.canonical(data))
    with pytest.raises(ValueError):
        roll.identify(root, plate.digest(note))


@pytest.mark.parametrize(
    "fault",
    ["extra", "missing", "wrong-image", "new-time", "linked", "alias", "width", "scene", "hidden"],
)
def test_files_bound_to_external_receipts(reel, fault):
    root, owner, pin = reel
    folder = root / "Pictures"
    frame = folder / "0001.png"
    if fault == "extra":
        (folder / "0028.png").touch()
    elif fault == "missing":
        (folder / "0027.json").unlink()
    elif fault == "wrong-image":
        frame.write_bytes((folder / "0002.png").read_bytes())
    elif fault == "new-time":
        replace_record(folder / "0012.json", "seconds", 20)
    elif fault == "linked":
        frame.unlink()
        frame.symlink_to(folder / "0002.png")
    elif fault == "alias":
        os.link(frame, root.parent / "alias")
    elif fault == "width":
        frame.write_bytes(
            frame.read_bytes()[:16] + struct.pack(">I", 960) + frame.read_bytes()[20:]
        )
        replace_record(folder / "0001.json", "image", plate.digest(frame))
    elif fault == "scene":
        (root / "Detail.blend").write_bytes(b"different")
    elif fault == "hidden":
        (root / ".shadow").touch()
    with pytest.raises((OSError, ValueError)):
        roll.measure(root, owner, "After", pin)


def test_subprocess_guards(monkeypatch, tmp_path):
    exe = tmp_path.resolve() / "dummy"
    exe.touch()

    def simulate(cmd, **kwargs):
        assert cmd == [
            str(exe),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            "test.py",
            "--",
            "--verify",
            "expected",
        ]
        assert kwargs["timeout"] <= 720 and not kwargs.get("shell")
        return SimpleNamespace(stdout=simulate.payload, returncode=simulate.rc)

    monkeypatch.setattr(finish.subprocess, "run", simulate)

    def run():
        return finish.invoke(exe, Path("test.py"), ["--verify", "expected"], "CUT ")

    simulate.payload = b"hello\nCUT passed\nbye"
    simulate.rc = 0
    assert run() == "passed"
    simulate.rc = 1
    with pytest.raises(ValueError):
        run()
    simulate.rc = 0
    for payload in (b"no evidence", b"CUT old\nCUT new\n"):
        simulate.payload = payload
        with pytest.raises(ValueError):
            run()


@pytest.mark.parametrize("version", ["Before", "After"])
def test_contact_independent_of_declared_picture(monkeypatch, version, tmp_path):
    cues = direct.cues(version, CUES)
    track = {"picture": {"cues": cues}, "sound": {"pass": True}}
    n = len(direct.edit(version))
    result = {
        "pass": True,
        "frames": n,
        "samples_per_channel": n * 2000,
        "files": {"Review.mp4": track, "Master.mov": json.loads(json.dumps(track))},
    }
    monkeypatch.setattr(finish.sound_check, "check", lambda *a: result)
    doc = {"version": version, "edit": direct.edit(version), "cues": list(map(list, cues))}
    assert finish.contact(tmp_path, doc) == json.loads(json.dumps(result))
    track["picture"]["cues"] = cues[1:]
    with pytest.raises(ValueError):
        finish.contact(tmp_path, doc)
    track["picture"]["cues"] = cues
    result["files"]["Master.mov"]["sound"]["pass"] = False
    with pytest.raises(ValueError):
        finish.contact(tmp_path, doc)


def test_undo_accepts_only_subsample_noise_and_silent_tail_variation():
    mix = {
        "extra_samples_per_channel": 0,
        "format": "F32",
        "max_error_lsb": 0,
        "pcm16_matches": True,
        "pcm_scale": 32767,
    }
    first = {"native_mix": mix, "frames": 129, "audible": "stems"}
    returned = {**first, "native_mix": dict(mix, extra_samples_per_channel=16, max_error_lsb=0.125)}
    signature = finish.editor_signature(first)
    assert signature == finish.editor_signature(returned)
    assert returned["native_mix"]["extra_samples_per_channel"] == 16
    for altered in [dict(first, frames=128), dict(first, audible="master")]:
        assert signature != finish.editor_signature(altered)
    for fault in (
        {"max_error_lsb": 1},
        {"max_error_lsb": float("nan")},
        {"max_error_lsb": -0.01},
        {"max_error_lsb": False},
        {"extra_samples_per_channel": 33},
        {"extra_samples_per_channel": 1.5},
        {"pcm16_matches": False},
        {"pcm_scale": 32768},
        {"format": "F64"},
    ):
        with pytest.raises(ValueError, match="native audio readback"):
            finish.editor_signature(dict(first, native_mix=mix | fault))


def test_no_overwrite_or_linked_copy(tmp_path):
    root = tmp_path.resolve()
    existing = root / "keep"
    existing.write_bytes(b"keep")
    source = root / "source"
    source.write_bytes(b"other")
    with pytest.raises((ValueError, FileExistsError)):
        finish.copy(source, existing)
    assert existing.read_bytes() == b"keep"
    alias = root / "link"
    alias.symlink_to(source)
    with pytest.raises(ValueError):
        finish.copy(alias, root / "new")
    assert not (root / "new").exists()
    with pytest.raises(ValueError):
        stock.target(root / "nested", root)


def test_preflight_rejects_incompatible_late_detail_before_filling_gaps(reel):
    root, owner, _ = reel
    folder = root / "Pictures"
    for suffix in ("png", "json"):
        (folder / f"0001.{suffix}").unlink()
    args = (folder, owner, "fake", direct.DETAIL, 1920, 2)
    keys = ("take", "device")
    assert len(stock.preflight(*args, fields=keys)) == 52
    replace_record(folder / "0027.json", "device", "another device")
    with pytest.raises(ValueError, match="incompatible"):
        stock.preflight(*args, fields=keys)
    assert not (folder / "0001.png").exists()
