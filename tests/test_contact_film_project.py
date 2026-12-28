"""Synthetic assembly, insert receipts and stereo impulses. No plate or renderer."""

import hashlib
import importlib
import struct
import wave
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
project = importlib.import_module("experiments.contact_film.project")
plate, stock = project.plate, project.stock

CUES = [
    [7, "press"],
    [19, "release"],
    [42, "press"],
    [51, "release"],
    [126, "press"],
    [142, "release"],
]
EDIT = range(28, 47)
CAMERA = {"turn": 1, "hardware": "test"}
SOURCE = hashlib.sha256(b"synthetic plate").hexdigest()
RIGHTS = {
    "original": SOURCE,
    "author": "LGR",
    "purpose": "Synthetic fixture",
    "obtained": "synthetic",
    "title": "Synthetic fixture",
    "source": "https://example.invalid/fixture",
    "license": plate.LICENSE,
    "modifications": "Synthetic insert and effects. No original audio.",
    "notice": "Private test. No endorsement or release.",
}


def _shoot(root, parent=None):
    # Only stock.picture's header and a unique exposure tag. Never decode these.
    folder = root / "Pictures"
    folder.mkdir(parents=True)
    (root / "Insert.blend").write_bytes(root.name.encode())
    owner = plate.digest(root / "Insert.blend")
    if parent is None:
        doc = root / "owner.json"
        frames = range(1, 75)
        plate.write(
            doc,
            {
                "project": owner,
                "turn": 1,
                "width": 1920,
                "blender": "test",
                "samples": 8,
                "sources": stock.sources(
                    ("bench", "metal", "movement", "plate", "jewel", "stock"),
                    ("scene", "barrel", "diaphragm", "delivery"),
                ),
            },
        )
    else:
        doc = root / "hesitation.json"
        frames = EDIT
        plate.write(
            doc,
            {
                "project": owner,
                "parent": parent[1],
                "original": plate.digest(parent[0] / "Insert.blend"),
                "code": project.delay.authors(),
                "range": [28, 46],
                "delay": 2,
            },
        )
    pin = plate.digest(doc)
    ledger = hashlib.sha256()
    header = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", 1920, 1080, 16, 2)
    for f in frames:
        image = folder / f"{f:04}.png"
        image.write_bytes(header + root.name.encode() + bytes([f]))
        stamp = image.with_suffix(".json")
        plate.write(
            stamp,
            {
                "input": pin,
                "image": plate.digest(image),
                "frame": f,
                "hardware": "test",
                "seconds": 0.25,
            },
        )
        ledger.update(hashlib.sha256(stamp.read_bytes()).digest())
    return root, pin, ledger.hexdigest()


def markers(cues, directed, late):
    # One stereo pair per cue for filesystem tests. Test the full sample clock separately.
    assert cues == CUES and (directed or not late)
    frames = [f for f, _ in cues]
    if directed:
        frames = [44 if late else 42, 93, 116, 125, 200, 216]
    latch = np.array([[f, -f] for f in frames], dtype=np.int16)
    room = np.full_like(latch, -19)
    return {"latch": latch, "room": room}, latch + room


def make_seat(root, monkeypatch, *, studio=True, rights=RIGHTS):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected decoder or procedural audio request")

    monkeypatch.setattr(plate, "SOURCE", SOURCE)
    monkeypatch.setattr(plate, "TITLE", RIGHTS["title"])
    monkeypatch.setattr(plate, "URL", RIGHTS["source"])
    for name in ("frames", "probe", "original"):
        monkeypatch.setattr(plate, name, forbidden)
    monkeypatch.setattr(project.weave, "load", forbidden)
    monkeypatch.setattr(project.foley, "render", forbidden)
    monkeypatch.setattr(project, "sounds", markers)
    assembly = root / "Assembly"
    live = assembly / "Live"
    live.mkdir(parents=True)
    for f in range(1, 143):
        (live / f"{f:04}.png").write_bytes(b"live" + bytes([f]))
    plate.write(assembly / "license.json", rights)
    doc = assembly / "assembly.json"
    plate.write(
        doc,
        {
            "source": SOURCE,
            "camera": CAMERA,
            "cues": CUES,
            "code": project.weave.version(),
            "files": stock.tree(assembly),
        },
    )
    insert = _shoot(root / "Normal") if studio else None
    alternate = _shoot(root / "Late", insert) if studio else None
    return SimpleNamespace(
        assembly=assembly, pin=plate.digest(doc), insert=insert, alternate=alternate
    )


def _impulses(count, cues, *, macro):
    blank = np.zeros((count * 2000, 2), dtype=np.int16)
    stems = {"room": blank.copy()}
    if macro is not None:
        stems["cam"] = blank.copy()
        stems["cam"][(macro - 1) * 2000] = (1, -3)
    for value, name in enumerate(("case", "latch", "spring", "skin"), 1):
        stems[name] = blank.copy()
        for frame, kind in cues:
            sign = 1 if kind == "press" else -1
            stems[name][(frame - 1) * 2000] = (sign * value, -2 * sign * value)
    return stems, sum(stems.values())


@pytest.mark.parametrize(
    "directed,late,frames",
    [
        (False, False, [7, 19, 42, 51, 126, 142]),
        (True, False, [42, 93, 116, 125, 200, 216]),
        (True, True, [44, 93, 116, 125, 200, 216]),
    ],
    ids=["original", "directed", "hesitation"],
)
def test_picture_and_stereo_clocks_through_last_release(monkeypatch, directed, late, frames):
    monkeypatch.setattr(project.foley, "render", _impulses)
    shots, cues, macro = project.timing(CUES, directed, late)
    expected = [("Live", i) for i in range(1, 143)]
    if directed:
        expected[6:6] = [("Insert", i) for i in range(1, 75)]
    assert shots == expected and macro == (7 if directed else None)
    assert [list(c) for c in cues] == [[f, a] for f, (_, a) in zip(frames, CUES, strict=True)]
    assert shots[frames[0] - 1] == (("Insert", 38 if late else 36) if directed else ("Live", 7))
    # The real delay operates on the undelayed impulses exactly once.
    stems, mix = project.sounds(CUES, directed, late)
    expected_mix = np.zeros((len(expected) * 2000, 2), dtype=np.int16)
    if directed:
        expected_mix[12000] = (1, -3)
    for i, frame in enumerate(frames):
        expected_mix[(frame - 1) * 2000] = (-10, 20) if i % 2 else (10, -20)
    np.testing.assert_array_equal(mix, expected_mix)
    assert np.flatnonzero(stems["latch"][:, 0]).tolist() == [(f - 1) * 2000 for f in frames]


@pytest.mark.parametrize("fault", ["short", "dtype", "wrap"])
def test_audio_must_match_clock_and_unwrapped_sum(monkeypatch, fault):
    samples = np.full((142 * 2000, 2), 16384 if fault == "wrap" else 1, dtype=np.int16)
    mix = samples + samples
    if fault == "short":
        mix = mix[:-1]
    if fault == "dtype":
        mix = mix.astype("i4")
    monkeypatch.setattr(
        project.foley, "render", lambda *a, **kw: ({"a": samples, "b": samples}, mix)
    )
    with pytest.raises(
        ValueError, match="inexact stem print" if fault == "wrap" else "audio clock"
    ):
        project.sounds(CUES, False, False)


def test_hesitation_replaces_only_named_exposures_and_preserves_parent(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch)
    original = stock.tree(root)
    parent, revised = root / "Directed", root / "Hesitation"
    first = project.prepare(seat.assembly, seat.pin, parent, insert=seat.insert)
    before = stock.tree(parent)
    second = project.prepare(
        seat.assembly, seat.pin, revised, insert=seat.insert, alternate=seat.alternate
    )
    old, new = project.opened(parent, first), project.opened(revised, second)
    assert first != second and old["pcm"] != new["pcm"]
    assert old["assembly"] == new["assembly"] == seat.pin
    assert old["studio"] == new["studio"]
    assert new["studio"]["receipts"] == seat.insert[2]
    assert old["alternate"] is None and old["replacement_frames"] == []
    assert new["alternate"] == {
        "seal": seat.alternate[1],
        "receipts": seat.alternate[2],
        "seconds": 4.75,
        "count": 19,
    }
    assert new["replacement_frames"] == list(EDIT)
    assert old["timeline"] == new["timeline"]
    assert old["cues"][0] == [42, "press"] and new["cues"][0] == [44, "press"]
    assert old["cues"][1:] == new["cues"][1:]
    assert "contact_film/click.py" in new["code"].keys() - old["code"].keys()
    for f in range(1, 75):
        source = seat.alternate if f in EDIT else seat.insert
        assert (revised / f"Insert/{f:04}.png").read_bytes() == (
            source[0] / f"Pictures/{f:04}.png"
        ).read_bytes()
    changed = {key for key in old["files"] if old["files"][key] != new["files"][key]}
    assert changed == {f"Insert/{f:04}.png" for f in EDIT} | {
        "Audio/Stems/latch.wav",
        "Audio/Mix.wav",
    }
    assert plate.read(revised / "license.json") == RIGHTS
    with wave.open(str(revised / "Audio/Mix.wav"), "rb") as wav:
        assert wav.getparams()[:4] == (2, 2, 48000, 6)
        pcm = wav.readframes(6)
    assert pcm == b"".join(struct.pack("<hh", f - 19, -f - 19) for f, _ in new["cues"])
    assert hashlib.sha256(pcm).hexdigest() == new["pcm"]
    assert stock.tree(parent) == before and stock.tree(root, ("Directed", "Hesitation")) == original


def test_bind_both_camera_ledgers_direction_and_device(tmp_path, monkeypatch):
    seat = make_seat(tmp_path.resolve(), monkeypatch)
    state = {"camera": CAMERA}
    with pytest.raises(ValueError, match="missing parent"):
        project.cameras(state, None, seat.alternate)
    with pytest.raises(ValueError, match="different receipt ledger"):
        project.cameras(state, (*seat.insert[:2], seat.alternate[2]), None)
    with pytest.raises(ValueError, match="wrong change receipt"):
        project.cameras(state, seat.insert, (*seat.alternate[:2], seat.insert[2]))
    for change in ({"turn": -1}, {"hardware": "other"}):
        with pytest.raises(ValueError, match="direction or hardware"):
            project.cameras({"camera": {**CAMERA, **change}}, seat.insert, None)


def test_reopen_checks_pin_then_recomputes_edit(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch, studio=False)
    dest = root / "Original"
    pin = project.prepare(seat.assembly, seat.pin, dest)
    doc = dest / "production.json"
    plan = plate.read(doc)
    assert plan["studio"] is None and not (dest / "Insert").exists()
    with monkeypatch.context() as patch:
        patch.setattr(project, "version", lambda late: {"different": "code"})
        with pytest.raises(ValueError, match="different post version"):
            project.opened(dest, pin)
    for field, index, value in (("timeline", 6, ["Live", 6]), ("cues", 0, [8, "press"])):
        changed = list(plan[field])
        changed[index] = value
        doc.write_bytes(plate.canonical({**plan, field: changed}))
        with pytest.raises(ValueError, match="wrong film"):
            project.opened(dest, pin)
        with pytest.raises(ValueError, match="wrong edit"):
            project.opened(dest, plate.digest(doc))


def test_foreign_license_and_alternate_without_insert_stop_before_copy(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch, studio=False, rights={**RIGHTS, "original": "other"})
    with pytest.raises(ValueError, match="wrong source"):
        project.prepare(seat.assembly, seat.pin, root / "Film")
    with pytest.raises(ValueError, match="needs an insert"):
        project.timing(CUES, False, True)
    assert not (root / "Film").exists()


@pytest.mark.parametrize("when,reason", [("before", "wrong exposure"), ("after", "copy mismatch")])
def test_take_checks_both_sides_of_the_copy(tmp_path, monkeypatch, when, reason):
    root = tmp_path.resolve()
    src = root / "Input"
    src.mkdir()
    (root / "Live").mkdir()
    image = src / "0001.png"
    image.write_bytes(b"one")
    expected = plate.digest(image)
    if when == "before":
        image.write_bytes(b"other")
    else:
        monkeypatch.setattr(project.shutil, "copyfile", lambda a, b: b.write_bytes(b"short"))
    with pytest.raises(ValueError, match=reason):
        project.take(root, "Live", 1, src, expected)
    if when == "before":
        assert not (root / "Live/0001.png").exists()


def test_source_change_during_print_stops_publication(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch, studio=False)

    def change_credit(*args):
        (seat.assembly / "license.json").write_bytes(plate.canonical({**RIGHTS, "notice": "new"}))
        return markers(*args)

    monkeypatch.setattr(project, "sounds", change_credit)
    with pytest.raises(ValueError, match="different contents"):
        project.prepare(seat.assembly, seat.pin, root / "Film")
    assert list(root.iterdir()) == [seat.assembly]


def test_interrupted_mix_leaves_no_project_and_can_retry(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch, studio=False)
    before = stock.tree(root)
    dest = root / "Show"
    write = project.print_wave

    def interrupt(path, samples):
        write(path, samples)
        if path.name == "Mix.wav":
            raise InterruptedError("after mix")

    with monkeypatch.context() as patch:
        patch.setattr(project, "print_wave", interrupt)
        with pytest.raises(InterruptedError, match="after mix"):
            project.prepare(seat.assembly, seat.pin, dest)
    assert stock.tree(root) == before
    pin = project.prepare(seat.assembly, seat.pin, dest)
    assert project.opened(dest, pin)["assembly"] == seat.pin


@pytest.mark.parametrize(
    "missing",
    ["author", "modifications", "license", "notice", "title", "source", "purpose", "obtained"],
)
def test_rights_survive_even_with_new_seal(tmp_path, monkeypatch, missing):
    root = tmp_path.resolve()
    rights = dict(RIGHTS)
    del rights[missing]
    seat = make_seat(root, monkeypatch, studio=False, rights=rights)
    with pytest.raises(ValueError, match="incomplete license"):
        project.prepare(seat.assembly, seat.pin, root / "Film")
    assert not (root / "Film").exists()


def test_new_identity_cannot_replace_a_camera_parent(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    seat = make_seat(root, monkeypatch)
    dest = root / "Film"
    project.prepare(seat.assembly, seat.pin, dest, insert=seat.insert, alternate=seat.alternate)
    path = dest / project.DOC
    data = plate.read(path)
    for field, value, why in (
        ("studio", None, "missing studio"),
        ("replacement_frames", [], "replacement interval"),
    ):
        path.write_bytes(plate.canonical({**data, field: value}))
        with pytest.raises(ValueError, match=why):
            project.opened(dest, plate.digest(path))
