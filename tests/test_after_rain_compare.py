import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
from experiments.after_rain import compare as c
from experiments.after_rain import production as p


def test_timeline_changes():
    before = p.direction({})
    after = p.direction({"starts": [47, 109, 166]}, before)
    assert c.rolls(before, after) == [47, 48, 105, 106, 107, 108, 166, 167, 168]
    before = list(range(240))
    after = before.copy()
    after[0], after[-1] = after[-1], after[0]
    assert c.changes(before, after) == [1, 240]
    with pytest.raises(ValueError):
        c.changes(after, before[1:])


def test_cut_cannot_substitute_handle():
    doc = {"scene_manifest": "a", "plates": 1, "files": {"scene.json": "a", "Scene.blend": "b"}}
    for i, f in c.records.coordinates():
        path = c.records.plate(Path("."), i, f)
        doc["files"][str(path)] = f
        doc["files"][str(path.with_suffix(".json"))] = i
    rev = json.loads(json.dumps(doc))
    assert c.preserved(doc, rev) == 264
    rev["files"]["Plates/02/0045.json"] = 31
    with pytest.raises(ValueError, match="camera"):
        c.preserved(doc, rev)


def test_stereo_boundaries():
    first = p.direction({})
    last = p.direction({"timings": {"pool": [92, 101, 109]}, "gains": {"canopy": -3}}, first)
    assert c._allowed("canopy", first, last).all()
    moved = c._allowed("drops", first, last)
    assert np.flatnonzero(moved).tolist() == list(range(91 * 2000, 109 * 2000))
    assert not c._allowed("recovery", first, last).any()
    left = np.zeros((480000, 2), np.int16)
    right = left.copy()
    left[182000, 0] = -32768
    right[182000, 0] = 32767
    right[217999, 1] = -7
    assert c.samples(left, right, moved) == {
        "changes": 2,
        "first": 182000,
        "last": 217999,
        "peak_lsb": 65535,
    }
    right[218000, 0] = 1
    with pytest.raises(ValueError, match="outside"):
        c.samples(left, right, moved)
    with pytest.raises(ValueError, match="clock"):
        c.samples(left, right[1:], moved)


def test_disjoint_foley():
    cfg = p.direction({})
    other = p.direction({"gains": {"pushes": -2}}, cfg)
    pixels = c._allowed("pushes", cfg, other).reshape(240, 2000)
    assert pixels[181].all() and pixels[223].all()
    assert not pixels[196].any()
    assert not c._allowed("drops", cfg, other).any()


def test_decoded_hashes():
    header = ["#tb 0: 1/24", "#hash: SHA256"]
    rows = [f"0,{i},{i},1,42,{i:064x}" for i in range(240)]

    def decode(lines):
        return c.frames_from_table("\n".join(lines).encode(), 42)

    assert decode(header + rows)[-1] == f"{239:064x}"
    for broken in (
        rows,
        header + rows[:-1],
        header + rows[::-1],
        header + rows + [rows[1]],
        header + rows[1:],
        header + rows[:-1] + [rows[239][:-1]],
    ):
        with pytest.raises(ValueError):
            decode(broken)


def test_unchanged_invisible_lettering(tmp_path):
    from PIL import Image

    a, b = (tmp_path / name for name in ("a", "b"))
    for k, root in enumerate((a, b)):
        (root / "Overlays").mkdir(parents=True)
        for f in range(209, 241):
            im = Image.new("RGBA", (4, 3), (k * 255, 0, 0, 255 if k and f == 239 else 0))
            im.save(root / "Overlays" / f"{f:04}.png")
    folder = a / "Plates" / "04"
    folder.mkdir(parents=True)
    for f in range(209, 241):
        c.beats.cv2.imwrite(str(folder / f"{f:04}.png"), np.zeros((3, 4, 3), np.uint16))
    assert c.titles((a, b), (4, 3)) == [239]


@pytest.mark.parametrize("fault", ["clock", "pair", "bytes", "receipt", None])
def test_shared_delivery_profile(tmp_path, monkeypatch, fault):
    out = tmp_path / "Delivery"
    out.mkdir()

    def replay(images, audio, dest, **kwargs):
        assert (
            dest == out
            and images == tmp_path / "Pictures"
            and audio == tmp_path / "Audio" / "Mix.wav"
        )
        assert kwargs == {
            "count": 240,
            "size": (1920, 1080),
            "review": "After Rain.mp4",
            "aac": "independent",
        }
        files = {}
        for name in ("After Rain.mp4", "Master.mov"):
            target = out / name
            target.write_bytes(name.encode())
            files[name] = {"sha256": p.digest(target)}
        doc = {"files": files, "aac_profile": "independent"}
        if fault == "clock":
            doc["aac_profile"] = "default"
        if fault == "pair":
            files.pop("Master.mov")
        if fault == "bytes":
            (out / "Master.mov").write_bytes(b"altered")
        (out / "delivery.json").write_text(
            json.dumps({} if fault == "receipt" else doc, indent=2) + "\n"
        )
        return doc

    monkeypatch.setattr(p.delivery, "verify", replay)
    if fault:
        with pytest.raises(ValueError):
            p._export(tmp_path, 1920, True)
    else:
        assert p._export(tmp_path, 1920, True)["aac_profile"] == "independent"
