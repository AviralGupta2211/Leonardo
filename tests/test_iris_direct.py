"""Simulate a late creative note and independently inspect its affected intervals."""

import argparse
import hashlib
import itertools
import json

import pytest

from experiments.iris import direct, edit, finish


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_whole_handle_ranges(n):
    for delta in range(-4, 5):
        starts = [61, 133, 205, 277]
        starts[n] += delta
        cut = edit.parse_cut(",".join(map(str, starts)))
        used = []
        for shot, (_, _, first, stop, a, b) in enumerate(edit.layout(cut), 1):
            if shot <= 5:
                assert first <= a < b <= stop
                used.extend([shot] * (b - a))
        assert used == [finish.pick(f, cut) for f in finish.FRAMES]


@pytest.mark.parametrize(
    "s", ["57,130", "61,129,209", "56", "65,130,210,277", "60,133,201,282", "61,132,201,277,"]
)
def test_disallow_invalid_requests(s):
    with pytest.raises((ValueError, argparse.ArgumentTypeError)):
        edit.parse_cut(s)


def test_endpoints_together():
    for values in itertools.product((-4, 4), repeat=4):
        cut = tuple(v + o for v, o in zip(values, (61, 133, 205, 277), strict=True))
        for shot, (_, _, first, stop, a, b) in enumerate(edit.layout(cut), 1):
            if shot <= 5:
                assert first <= a < b <= stop
                assert all(finish.pick(f, cut) == shot for f in range(a, b))


def _views(cut):
    exposed = [str(finish.pick(f, cut)) for f in finish.FRAMES]
    return {"preview": exposed.copy(), "lossless": exposed.copy()}


def test_independent_undo():
    note = (61, 130, 208, 277)
    digest = hashlib.sha256("".join(_views(61)["lossless"]).encode("ascii")).hexdigest()
    source = {k: {"sha256": [digest]} for k in ("preview", "lossless")}
    checked = direct.compare(note, _views(note), _views(61), source)
    assert (
        checked["preview"]["changed"]
        == checked["lossless"]["changed"]
        == [
            130,
            131,
            132,
            205,
            206,
            207,
        ]
    )
    for key in ("preview", "lossless"):
        bad = _views(61)
        bad[key][10] = "slip"
        with pytest.raises(ValueError):
            direct.compare(note, _views(note), bad, source)
        wrong = _views(note)
        wrong[key][129] = "2"
        with pytest.raises(ValueError):
            direct.compare(note, wrong, _views(61), source)


def test_note_receipt_and_inputs(tmp_path):
    pictures = tmp_path / "Note/Pictures"
    pictures.mkdir(parents=True)
    (tmp_path / "Audio").mkdir()
    for directory in ("Audio", "Note"):
        (tmp_path / directory / "Mix.wav").write_bytes(b"pcm")
    for f in range(1, 361):
        (pictures / f"{f:04}.png").write_bytes(str(f).encode())
    note = {
        "schema": "leonardo-recut/1",
        "approved": [1, 61, 133, 205, 277],
        "before": [1, 61, 133, 205, 277],
        "starts": [1, 61, 130, 208, 277],
        "mix": finish.sha(tmp_path / "Audio/Mix.wav"),
        "pictures": {p.name: finish.sha(p) for p in pictures.iterdir()},
    }
    names = tmp_path / "Note/Recut.json"
    names.write_text(json.dumps(note))
    receipt = finish.sha(names)
    assert direct.read_note(tmp_path, receipt) == (61, 130, 208, 277)
    with pytest.raises(ValueError):
        direct.read_note(tmp_path, "1" * 64)
    for item in (tmp_path / "Note/Mix.wav", pictures / "0101.png"):
        keep = item.read_bytes()
        item.write_bytes(b"slip")
        with pytest.raises(ValueError):
            direct.read_note(tmp_path, receipt)
        item.write_bytes(keep)
    for starts in (note["before"], [1, 61, 129, 208, 283], [True, 61, 130, 208, 277]):
        names.write_text(json.dumps({**note, "starts": starts}))
        with pytest.raises(ValueError):
            direct.read_note(tmp_path, finish.sha(names))


def test_roll_names_exact_parent_and_cuts(tmp_path):
    source = tmp_path / "Directed.blend"
    source.write_bytes(b"earlier take")
    key = edit.predecessor(source, 61)
    assert key == edit.predecessor(source, (61, 133, 205, 277))
    assert key != edit.predecessor(source, (61, 130, 208, 277))
    duplicate = tmp_path / "Revision.blend"
    duplicate.write_bytes(source.read_bytes())
    assert key != edit.predecessor(duplicate, 61)
    source.write_bytes(b"later take")
    assert key != edit.predecessor(source, 61)


def test_preserve_every_source_on_late_change(tmp_path, monkeypatch):
    monkeypatch.setattr(finish, "FRAMES", range(1, 3))
    record = {"exposures": {}, "takes": [], "deliveries": {}}
    for key, name in (("scene", "Scene.blend"), ("scene_manifest", "scene.json")):
        source = tmp_path / name
        source.write_bytes(name.encode())
        record["exposures"][key] = finish.sha(source)
    for name, cut in finish.TAKES:
        project = tmp_path / (name + ".blend")
        project.write_bytes(name.encode())
        take = {"name": name, "cut": cut, "project": finish.sha(project)}
        record["takes"].append(take)
        if name == "Undo":
            take["picture_files"] = record["takes"][0]["picture_files"]
            continue
        base = tmp_path / "Screen" / name
        pictures = base / "Pictures"
        pictures.mkdir(parents=True)
        for i in finish.FRAMES:
            (pictures / f"{i:04}.png").write_bytes(f"{name}{i}".encode())
        take["picture_files"] = finish.picture_digest(pictures)
        archive = base / "Delivery"
        archive.mkdir()
        files = {}
        for movie in ("Iris.mp4", "Master.mov"):
            (archive / movie).write_bytes((name + movie).encode())
            files[movie] = {"sha256": finish.sha(archive / movie)}
        record["deliveries"][name] = {"files": files}
        (archive / "delivery.json").write_text(json.dumps({"files": files}))
    direct.originals(tmp_path, record)
    for item in list(tmp_path.rglob("*")):
        if item.is_file():
            data = item.read_bytes()
            item.write_bytes(b"changed")
            with pytest.raises(ValueError):
                direct.originals(tmp_path, record)
            item.write_bytes(data)
    (tmp_path / "Screen/Revision/Pictures/0003.png").touch()
    with pytest.raises(ValueError):
        direct.originals(tmp_path, record)
