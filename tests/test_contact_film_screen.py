"""Exercise publication and replay with byte tags, six stereo markers and stubbed tools."""

import hashlib
import importlib
import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")
screen = importlib.import_module("experiments.contact_film.screen")
fixtures = importlib.import_module(
    ".test_contact_film_project" if __package__ else "test_contact_film_project", __package__
)
project, plate, stock = screen.project, screen.plate, screen.stock


@pytest.fixture
def studio(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    app = root / "stub only"
    app.write_bytes(b"not executable")
    calls = SimpleNamespace(root=root, app=app, native=[], exports=[], changes={})

    def run(args, *, stdin, stdout, stderr, timeout, check):
        assert args[:9] == [
            str(app),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(stock.HERE / "cut.py"),
            "--",
        ]
        assert (stdin, stdout, stderr) == (subprocess.DEVNULL, subprocess.PIPE, subprocess.STDOUT)
        assert timeout > 0 and not check
        folder = Path(args[9])
        macro = int(args[args.index("--macro") + 1]) if "--macro" in args else None
        pin = args[args.index("--verify") + 1] if "--verify" in args else None
        calls.native.append((folder, macro, pin))
        path = folder / "Cut.blend"
        if pin is None:
            assert not path.exists()
            path.write_bytes(b"synthetic cut")
        # This is the native tool's message contract. No real cut or decode takes place.
        count = 142 if macro is None else 216
        result = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "macro": macro,
            "reopened": True,
            "stem_sum_exact": True,
            "mapped_frames": count,
            "frames": count,
            "sample_rate": 48000,
            "fps": 24,
            "size": [1920, 1080],
            "stems": ["room", "case", "latch", "spring", "skin"]
            + ([] if macro is None else ["cam"]),
            "native_mix": {
                "pcm16_matches": True,
                "format": "F32",
                "pcm_scale": 32767,
                "extra_samples_per_channel": 0,
                "max_error_lsb": 0.0,
            },
            "samples_per_channel": 2000 * count,
            "audible": "stems",
            "rgb16_exact_frames": [1, count] if macro is None else [1, 6, 7, 80, 81, 216],
            **calls.changes,
        }
        return subprocess.CompletedProcess(
            args, 0, stdout=b"stub\nCUT " + json.dumps(result).encode() + b"\n"
        )

    def export(frames, mix, dest, *, count, review, aac, create=False):
        assert (review, aac) == ("Review.mp4", "independent")
        assert mix == dest.parent / "Audio/Mix.wav"
        assert sorted(p.name for p in frames.iterdir()) == [
            f"{i:04}.png" for i in range(1, count + 1)
        ]
        hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(frames.iterdir())]
        calls.exports.append((create, hashes))
        with wave.open(str(mix), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
        report = {"frames": count, "pcm_sha256": hashlib.sha256(raw).hexdigest()}
        if create:
            dest.mkdir()
            for name in (review, "Master.mov"):
                (dest / name).write_bytes(b"placeholder " + name.encode())
            plate.write(dest / "delivery.json", report)
        return report

    monkeypatch.setattr(screen.subprocess, "run", run)
    monkeypatch.setattr(screen.delivery, "deliver", lambda *a, **kw: export(*a, **kw, create=True))
    monkeypatch.setattr(screen.delivery, "verify", export)
    return calls


def _prepare(studio, monkeypatch, mode="original"):
    seat = fixtures.make_seat(studio.root, monkeypatch, studio=mode != "original")
    work = studio.root / "Edit"
    pin = project.prepare(
        seat.assembly,
        seat.pin,
        work,
        insert=seat.insert,
        alternate=seat.alternate if mode == "hesitation" else None,
    )
    return work, pin


@pytest.mark.parametrize("mode", ["original", "directed", "hesitation"])
def test_seat_to_cut_replay_and_exact_restore(studio, monkeypatch, mode):
    work, pin = _prepare(studio, monkeypatch, mode)
    root, app = studio.root, studio.app
    film, restored = root / "Film", root / "Undo"
    before = stock.tree(root)
    expected = [plate.digest(work / f"Live/{f:04}.png") for f in range(1, 143)]
    macro = None
    if mode != "original":
        macro = 7
        expected[6:6] = [plate.digest(work / f"Insert/{f:04}.png") for f in range(1, 75)]

    seal = screen.publish(work, pin, film, app)
    plan, report = screen.opened(film, seal)
    assert plan == plate.read(work / "production.json")
    assert report["project"] == pin and report["format"] == "contact-1"
    assert report["lossless"] == expected
    assert report["export"] == {"frames": len(expected), "pcm_sha256": plan["pcm"]}
    assert report["native"]["sha256"] == plate.digest(film / "Cut.blend")
    assert report["native"]["macro"] == macro
    assert report["native"]["mapped_frames"] == len(expected)
    assert plan["cues"][0] == [{"original": 7, "directed": 42, "hesitation": 44}[mode], "press"]
    assert report["code"].items() >= plan["code"].items()
    assert {"contact_film/screen.py", "contact_film/cut.py"} <= report["code"].keys()
    for path in ("license.json", "Delivery/license.json"):
        assert (film / path).read_bytes() == plate.canonical(fixtures.RIGHTS)

    snapshot = stock.tree(film)
    screen.verify(film, seal, app)
    screen.restore(film, seal, restored)
    screen.verify(restored, seal, app)
    assert stock.tree(film) == snapshot == stock.tree(restored)
    assert not (restored / "Cut.blend").samefile(film / "Cut.blend")
    assert stock.tree(root, ("Film", "Undo")) == before
    assert studio.exports == [(True, expected), (False, expected), (False, expected)]
    staged, replay, undo = studio.native
    assert staged[0] != work and not staged[0].exists() and staged[1:] == (macro, None)
    assert replay == (film, macro, report["native"]["sha256"])
    assert undo == (restored, macro, report["native"]["sha256"])


@pytest.mark.parametrize(
    "change",
    [
        {"reopened": False},
        {"stem_sum_exact": False},
        {"mapped_frames": 215},
        {"macro": 8},
        {"sha256": "0" * 64},
    ],
    ids=["not-reopened", "stem-sum", "short-map", "misplaced-insert", "wrong-cut"],
)
def test_native_receipt_must_match_the_edit(studio, change):
    studio.changes.update(change)
    with pytest.raises(ValueError, match="native edit"):
        screen.command(studio.app, studio.root, 7)


@pytest.mark.parametrize("status,lines", [(1, 1), (0, 0), (0, 2)])
def test_require_a_clean_exit_and_one_native_result(studio, monkeypatch, status, lines):
    output = subprocess.CompletedProcess([], status, stdout=b"CUT {}\n" * lines)
    monkeypatch.setattr(screen.subprocess, "run", lambda *a, **kw: output)
    with pytest.raises(ValueError, match="native verification"):
        screen.command(studio.app, studio.root, None)


def test_unchanged_native_pin_and_fresh_readback_required(studio, monkeypatch):
    work, pin = _prepare(studio, monkeypatch)
    film = studio.root / "Film"
    seal = screen.publish(work, pin, film, studio.app)
    with pytest.raises(ValueError, match="changed native project"):
        screen.command(studio.app, film, None, "f" * 64)
    for field, value in (
        ("audible", "master"),
        ("sample_rate", 44100),
        ("samples_per_channel", 284001),
        ("rgb16_exact_frames", [1]),
    ):
        studio.changes[field] = value
        with pytest.raises(ValueError, match="native readback"):
            screen.verify(film, seal, studio.app)
        studio.changes.clear()
    assert len(studio.exports) == 1

    doc = film / "release.json"
    report = plate.read(doc)
    report["lossless"].reverse()
    doc.write_bytes(plate.canonical(report))
    with pytest.raises(ValueError, match="release identity"):
        screen.verify(film, seal, studio.app)
    with pytest.raises(ValueError, match="fresh comparison failed"):
        screen.verify(film, plate.digest(doc), studio.app)
    assert len(studio.exports) == 2 and not list(studio.root.glob(".replay-*"))


def test_reject_project_substitution_and_changed_viewing_copy(studio, monkeypatch):
    work, pin = _prepare(studio, monkeypatch)
    film, dest = studio.root / "Film", studio.root / "Undo"
    seal = screen.publish(work, pin, film, studio.app)
    with pytest.raises(ValueError, match="release identity"):
        screen.restore(film, pin, dest)
    doc = film / "production.json"
    original = doc.read_bytes()
    doc.write_bytes(b"another project")
    with pytest.raises(ValueError, match="project identity"):
        screen.restore(film, seal, dest)
    doc.write_bytes(original)
    for relative in (
        "Cut.blend",
        "Delivery/license.json",
        "Delivery/Review.mp4",
        "Delivery/Master.mov",
    ):
        file = film / relative
        original = file.read_bytes()
        file.write_bytes(b"substitution")
        with pytest.raises(ValueError, match="different contents"):
            screen.restore(film, seal, dest)
        assert not dest.exists()
        file.write_bytes(original)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("timeline", "edit map disagrees"),
        ("frame", "different frame"),
        ("mix", "mix"),
        ("stem", "stem"),
        ("audio", "different approved audio"),
        ("rights", "rights record"),
        ("receipt", "export receipt"),
    ],
)
def test_replay_rechecks_bytes_and_export_records(studio, monkeypatch, fault, reason):
    # A one-frame conform and six stereo markers isolate each verifier from tree sealing.
    root = studio.root
    monkeypatch.setattr(project, "sounds", fixtures.markers)
    pcm = project.effects(root, fixtures.CUES, False, False)
    (root / "Live").mkdir()
    image = root / "Live/0001.png"
    image.write_bytes(b"one")
    plate.write(root / "license.json", fixtures.RIGHTS)
    plan = {
        "macro": None,
        "alternate": None,
        "live_cues": fixtures.CUES,
        "pcm": pcm,
        "timeline": [["Live", 1]],
        "files": {"Live/0001.png": plate.digest(image)},
    }
    (root / "Build").mkdir()
    screen.outputs(root, plan, root / "Build", create=True)
    if fault == "timeline":
        plan["timeline"][0][1] = 2
    elif fault == "frame":
        image.write_bytes(b"two")
    elif fault in ("mix", "stem"):
        path = root / ("Audio/Mix.wav" if fault == "mix" else "Audio/Stems/room.wav")
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
    elif fault == "audio":
        monkeypatch.setattr(screen.delivery, "verify", lambda *a, **kw: {"pcm_sha256": "different"})
    elif fault == "rights":
        (root / "Delivery/license.json").write_bytes(b"{}")
    else:
        (root / "Delivery/delivery.json").write_bytes(b"{}")
    (root / "Replay").mkdir()
    with pytest.raises(ValueError, match=reason):
        screen.outputs(root, plan, root / "Replay", create=False)


def test_post_cannot_reseal_changed_source_bytes(studio, monkeypatch):
    work, pin = _prepare(studio, monkeypatch)
    before = stock.tree(studio.root)
    deliver = screen.delivery.deliver

    def change_after_conform(frames, mix, dest, **kwargs):
        result = deliver(frames, mix, dest, **kwargs)
        # The staged release inventory will include this change. The original
        # production inventory must still rule it out before publication.
        (dest.parent / "Live/0142.png").write_bytes(b"changed")
        return result

    monkeypatch.setattr(screen.delivery, "deliver", change_after_conform)
    with pytest.raises(ValueError, match="post changed source"):
        screen.publish(work, pin, studio.root / "Film", studio.app)
    assert stock.tree(studio.root) == before


def test_interrupted_export_and_restore_preserve_inputs_and_allow_retry(studio, monkeypatch):
    work, pin = _prepare(studio, monkeypatch)
    root = studio.root
    film, dest = root / "Film", root / "Undo"
    before = stock.tree(root)

    def interrupt(frames, mix, folder, **kwargs):
        folder.mkdir()
        (folder / "partial").write_bytes(b"short")
        raise InterruptedError("export stopped")

    with monkeypatch.context() as patch:
        patch.setattr(screen.delivery, "deliver", interrupt)
        with pytest.raises(InterruptedError, match="export stopped"):
            screen.publish(work, pin, film, studio.app)
    assert stock.tree(root) == before
    seal = screen.publish(work, pin, film, studio.app)
    published = stock.tree(root)

    def stop_after_copy(folder, target):
        assert target == dest and plate.digest(folder / "release.json") == seal
        raise InterruptedError("undo stopped")

    with monkeypatch.context() as patch:
        patch.setattr(screen.delivery, "_publish", stop_after_copy)
        with pytest.raises(InterruptedError, match="undo stopped"):
            screen.restore(film, seal, dest)
    assert stock.tree(root) == published
    screen.restore(film, seal, dest)
    with pytest.raises(ValueError, match="fresh destination"):
        screen.restore(film, seal, dest)
    assert stock.tree(dest) == stock.tree(film)


@pytest.mark.parametrize(
    "field,value",
    [
        ("fps", 25),
        ("frames", 141),
        ("sample_rate", 1234),
        ("samples_per_channel", 1),
        ("native_mix", {}),
        ("stems", []),
        ("size", [640, 360]),
    ],
)
def test_native_clock_is_absolute_even_before_first_publish(studio, field, value):
    studio.changes[field] = value
    with pytest.raises(ValueError, match="native readback"):
        screen.command(studio.app, studio.root, None)
