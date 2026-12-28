"""Private package tests. All media below are inert placeholders unless marked."""

import importlib.util
import os
import shutil

import pytest

from experiments.after_rain import production as p
from experiments.after_rain import records as r
from experiments.after_rain.__main__ import arguments

requires_film = pytest.mark.skipif(
    not importlib.util.find_spec("numpy"),
    reason="film extra",
)


def test_untrusted_note():
    for string in ('{"starts":[],"starts":[]}', '{"title":{"x":2,"x":6}}', "x" * 5000):
        with pytest.raises(ValueError):
            p.note_json(string)
    args = arguments(["lock", "shoot", "a" * 64, "edit", "--blender", "/usr/local/bin/blender"])
    assert args.note == {}


@requires_film
def test_edits_are_absolute():
    first = p.direction(
        {"gains": {"drops": -4}, "starts": [48, 109, 169], "title": {"color": "mist"}}
    )
    original = r.canonical(first)
    second = p.direction({"gains": {"drops": -3}, "title": {"fade": 12}}, first)
    assert r.canonical(first) == original
    assert second["gains"]["drops"] == -3
    assert second["title"]["color"] == "mist" and second["title"]["fade"] == 12
    assert second["starts"] == [48, 109, 169]


@pytest.mark.parametrize(
    "note",
    [
        None,
        [],
        {"scene": "x"},
        {"title": {"filename": "x"}},
        {"gains": {"other": -5}},
        {"gains": {"drops": False}},
        {"gains": {"drops": float("nan")}},
        {"gains": {"pushes": 55}},
        {"timings": {"pass": [15, True, 40]}},
        {"timings": {"pool": [15, 24, 40]}},
        {"starts": [47, 105.0, 169]},
        {"starts": [49, 105, 191]},
        {"starts": "49,105,169"},
    ],
)
@requires_film
def test_invalid_notes(note):
    with pytest.raises(ValueError):
        p.direction(note)


@pytest.fixture
def sealed(tmp_path):
    pytest.importorskip("numpy")
    root = tmp_path / "locked"
    root.mkdir()
    (root / "Folder").mkdir()
    (root / "Folder" / "a").write_bytes(b"x")
    (root / "part").write_bytes(b"y")
    doc = {
        "format": p.FORMAT,
        "direction": p.direction({}),
        "post": p.post_digests(),
        "files": p.tree(root),
    }
    r.write(root / p.RECEIPT, doc)
    return root, r.digest(root / p.RECEIPT)


def test_relocate_exact_and_no_overwrite(tmp_path, sealed):
    src, seal = sealed
    out = tmp_path / "moved"
    assert p.relocate(src, seal, out) == seal
    assert p.opened(src, seal) == p.opened(out, seal)
    assert not os.path.samefile(src / "part", out / "part")
    with pytest.raises(ValueError, match="fresh"):
        p.relocate(src, seal, out)
    with pytest.raises(ValueError, match="inside"):
        p.relocate(src, seal, src / "nested")


@pytest.mark.parametrize("change", ["receipt", "extra", "link", "edit", "empty", "code"])
def test_block_stale_inputs_before_host(tmp_path, sealed, change, monkeypatch):
    src, seal = sealed
    if change == "link":
        (src / "linked").symlink_to(src / "Folder", target_is_directory=True)
    elif change == "empty":
        (src / "empty").mkdir()
    elif change == "code":
        monkeypatch.setattr(p, "post_digests", dict)
    else:
        name = {"receipt": p.RECEIPT, "extra": "extra", "edit": "Folder/a"}[change]
        (src / name).write_bytes(b"stale")
    out = tmp_path / "moved"
    with pytest.raises(ValueError):
        p.relocate(src, seal, out)
    assert not out.exists()
    with pytest.raises(ValueError):
        p.verify(src, seal, tmp_path / "does-not-exist")


def test_archive_copy_race(tmp_path, sealed, monkeypatch):
    src, seal = sealed
    out = tmp_path / "edit"
    original = shutil.copytree

    def conflict(*args, **kwargs):
        result = original(*args, **kwargs)
        out.mkdir(exist_ok=True)
        (out / "work").write_text("keep")
        return result

    monkeypatch.setattr(shutil, "copytree", conflict)
    with pytest.raises(OSError):
        p.relocate(src, seal, out)
    assert (out / "work").read_text() == "keep"
    assert r.digest(src / p.RECEIPT) == seal


@pytest.mark.parametrize("stop", ["edit", "export", "replay"])
def test_interruption_leaves_no_cut(tmp_path, monkeypatch, stop):
    pytest.importorskip("numpy")
    root = tmp_path / "shoot"
    dest = tmp_path / "cut"
    root.mkdir()
    (root / "scene.json").write_bytes(b"{}")
    (root / "Scene.blend").touch()
    (root / "Plates").mkdir()
    spec = {"width": 320}
    monkeypatch.setattr(p, "media", lambda *args: (spec, {}))
    monkeypatch.setattr(p, "_effects", lambda *a: None)
    before = p.tree(root)

    def fail(*args, **kwargs):
        raise InterruptedError

    monkeypatch.setattr(
        p.editor, "make", fail if stop == "edit" else lambda *a, **kw: {"pcm_sha256": "x"}
    )
    monkeypatch.setattr(p, "_export", fail if stop == "export" else lambda *a: {"pcm_sha256": "x"})
    monkeypatch.setattr(p, "opened", fail)
    with pytest.raises(InterruptedError):
        p.make(root, "1" * 64, dest, tmp_path / "unused", {})
    assert not dest.exists()
    assert p.tree(root) == before and list(tmp_path.iterdir()) == [root]


def test_regenerate_absolute_sound_and_type(tmp_path):
    pytest.importorskip("numpy")
    a, b, c = (tmp_path / k for k in "abc")
    for d in (a, b, c):
        d.mkdir()
    settings = p.direction({"gains": {"pass": -2}, "title": {"design": "stack"}})
    p._effects(a, settings, 320)
    p._effects(b, settings, 320)
    p._effects(c, p.direction({}), 320)
    assert p.tree(a) == p.tree(b)
    assert p.tree(a / "Overlays") != p.tree(c / "Overlays")
    changed = [name for name, h in p.tree(a / "Audio").items() if p.tree(c / "Audio")[name] != h]
    assert sorted(changed) == ["Mix.wav", "Stems/pass.wav", "score.json"]


def test_filesystem_identity_outranks_lexical_identity(tmp_path, sealed, monkeypatch):
    src, seal = sealed
    alias = tmp_path / "LOCKED"
    if not alias.exists():
        alias.mkdir()
        same = type(src).samefile

        def equivalent(a, b):
            return {a, b} == {alias, src} or same(a, b)

        monkeypatch.setattr(type(src), "samefile", equivalent)
    with pytest.raises(ValueError, match="inside"):
        p.relocate(src, seal, alias / "child")
    pytest.importorskip("cv2")
    from experiments.after_rain import compare

    with pytest.raises(ValueError, match="separate packages"):
        compare.compare(src, seal, alias, seal, {})
    with pytest.raises(ValueError, match="separate undo"):
        compare.distinct_undo(alias, (src, tmp_path))


@requires_film
def test_hide_large_stacked_title():
    first = p.direction({"title": {"height": 100, "design": "stack"}})
    changed = p.direction({"title": {"design": "off"}}, first)
    art = p.titles.Art(**changed["title"])
    assert list(art.rows()) == [] and art.opacity(238) == 0
