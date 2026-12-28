"""Freeze, relocate, edit and verify a private AFTER RAIN take.

Only open trusted local material. Keep the original manifest hash separately.
The seal verifies a copy. It does not authenticate a stranger or an executable.
No audio, scene, media or executable path is resolved from a creative note.
"""

import json
import math
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

from experiments.iris import delivery

from . import editor, records, titles, vse
from .records import canonical, digest, fresh, need, physical

WATCH = "After Rain.mp4"
MASTER = "Master.mov"
RECEIPT = "release.json"
FORMAT = "after-rain-1"
POST = ("__main__", "acoustics", "editor", "production", "titles", "vse")
LAB = ("delivery", "edit", "finish", "tile_color")


def post_digests():
    files = [records.HERE / (name + ".py") for name in POST]
    files.extend(records.HERE.parent / "iris" / (name + ".py") for name in LAB)
    return {str(f.relative_to(records.HERE.parent)): digest(f) for f in files}


def direction(note, base=None):
    """Materialize full settings. Later changes retain earlier choices.

    Gains and cue locations describe the absolute result from the original
    effects. An empty timing dictionary leaves earlier edits in place.
    """
    from . import acoustics

    if base is None:
        base = {
            "starts": list(vse.STARTS),
            "title": asdict(titles.Art()),
            "gains": dict.fromkeys(acoustics.STEMS, 0),
            "timings": {k: list(v) for k, v in acoustics.TIMINGS.items()},
        }
    need(isinstance(note, dict) and set(note) <= set(base), "unexpected direction")
    cfg = {"starts": note.get("starts", base["starts"])}
    need(type(cfg["starts"]) is list, "cut list")
    vse.layout(tuple(cfg["starts"]))
    for name in ("title", "gains", "timings"):
        delta = note.get(name, {})
        need(type(delta) is dict and delta.keys() <= base[name].keys(), f"unexpected {name}")
        cfg[name] = base[name] | delta
    titles.Art(**cfg["title"])
    for level in cfg["gains"].values():
        need(
            type(level) in (int, float) and -120 <= level <= 12 and math.isfinite(level),
            "expected dB between -120 and +12",
        )
    acoustics._timeline(cfg["timings"])
    return cfg


def tree(root, *, skip=()):
    """Bind names as well as contents. Include empty folders, reject aliases."""

    def visit(folder):
        physical(folder, "directory")
        for path in sorted(folder.iterdir()):
            if path.parent == root and path.name in skip:
                continue
            key = path.relative_to(root).as_posix()
            if path.is_dir():
                yield key + "/", None
                yield from visit(path)
            else:
                yield key, digest(path)

    return dict(visit(root))


def opened(root, seal):
    """Check every byte before calling any media application."""
    physical(root, "directory")
    path = root / RECEIPT
    need(digest(path) == records.token(seal), "changed release receipt")
    doc = records.read(path)
    need(doc["format"] == FORMAT and doc["post"] == post_digests(), "unknown release or code")
    need(canonical(direction(doc["direction"])) == canonical(doc["direction"]), "bad settings")
    need(tree(root, skip=(RECEIPT,)) == doc["files"], "changed package")
    need(digest(path) == seal, "receipt changed while reading")
    return doc


def media(root, seal):
    spec = records.metadata(root, seal)
    _, log = records.inventory(root, seal, spec)
    need(spec["width"] in (1920, 320), "use full size or the small demonstration")
    return spec, log


def transfer(source, target):
    physical(source, "directory")
    fresh(target)
    need(
        not any(parent.samefile(source) for parent in target.absolute().parents),
        "output inside source",
    )


def relocate(source, seal, destination):
    """A new location, also an exact undo when given the original sealed version."""
    transfer(source, destination)
    opened(source, seal)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        copied = Path(temp) / "Version"
        shutil.copytree(source, copied, symlinks=True)
        opened(copied, seal)
        opened(source, seal)
        delivery._publish(copied, destination)
    return seal


def _effects(root, cfg, width):
    from . import acoustics

    # Never apply a gain twice. Recreate the original tracks at the requested
    # cues, then apply absolute dB gains to these canonical samples once.
    audio = root / "Audio"
    gains = {k: v for k, v in cfg["gains"].items() if v != 0}
    if gains:
        with tempfile.TemporaryDirectory(dir=root) as temp:
            source, mix = Path(temp) / "Unity", Path(temp) / "Trim"
            acoustics.write(source, timings=cfg["timings"])
            acoustics.remix(source, mix, gains)
            delivery._publish(mix, audio)
    else:
        acoustics.write(audio, timings=cfg["timings"])
    titles.produce(root / "Overlays", titles.Art(**cfg["title"]), width)


def _export(root, width, check):
    """Use the shared delivery clock with independently coded review audio."""
    final = root / "Delivery"
    action = delivery.verify if check else delivery.deliver
    report = action(
        root / "Pictures",
        root / vse.MIX,
        final,
        count=240,
        size=(width, width * 9 // 16),
        review=WATCH,
        aac="independent",
    )
    need(report.get("aac_profile") == "independent", "wrong review profile")
    need(set(report["files"]) == {MASTER, WATCH}, "unexpected film pair")
    for name, data in report["files"].items():
        need(digest(final / name) == data["sha256"], "unexpected movie bytes")
    expected = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    need(physical(final / "delivery.json").read_bytes() == expected, "different delivery record")
    return report


def _finish(root, scratch, blender, cfg, width, *, check):
    derived = scratch if check else root
    _effects(derived, cfg, width)
    if check:
        for name in ("Audio", "Overlays"):
            need(tree(root / name) == tree(derived / name), "different sound or typography")
    edit = editor.make(root, tuple(cfg["starts"]), blender, check=check)
    exports = _export(root, width, check)
    need(edit["pcm_sha256"] == exports["pcm_sha256"], "editor and export use different mixes")
    return edit, exports


def _copy_camera(source, dest, seal, spec, log):
    for name in ("scene.json", "Scene.blend"):
        shutil.copy2(physical(source / name), dest / name)
    shutil.copytree(source / "Plates", dest / "Plates", symlinks=True)
    need(media(dest, seal) == (spec, log), "camera copy mismatch")


def make(source, seal, destination, blender, note, *, revision=False):
    """Publish a complete version, starting with a shoot or an existing release."""
    transfer(source, destination)
    code = post_digests()
    parent = opened(source, seal) if revision else None
    scene_id = parent["scene_manifest"] if parent else seal
    cfg = direction(note, parent["direction"] if parent else None)
    if parent:
        need(cfg != parent["direction"], "no change in direction")
    spec, log = media(source, scene_id)
    if parent:
        need(log == parent["plates"], "changed receipt ledger")
    else:
        need(
            {p.name for p in source.iterdir()} == {"Scene.blend", "scene.json", "Plates"},
            "lock requires the original shoot",
        )
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".post-") as temp:
        scratch = Path(temp)
        root = scratch / "Film"
        root.mkdir(mode=0o700)
        _copy_camera(source, root, scene_id, spec, log)
        edit, exports = _finish(root, scratch, blender, cfg, spec["width"], check=False)
        if parent:
            need(
                edit["lossless"] != parent["edit"]["lossless"]
                or edit["pcm_sha256"] != parent["edit"]["pcm_sha256"],
                "revision has no picture or sound change",
            )
            opened(source, seal)
        need(media(source, scene_id) == (spec, log), "source changed during finish")
        need(media(root, scene_id) == (spec, log), "camera changed during finish")
        need(post_digests() == code, "finishing code changed")
        doc = {
            "format": FORMAT,
            "post": code,
            "scene_manifest": scene_id,
            "parent_release": seal if parent else None,
            "plates": log,
            "direction": cfg,
            "edit": edit,
            "delivery": exports,
            "files": tree(root),
        }
        records.write(root / RECEIPT, doc)
        identity = digest(root / RECEIPT)
        opened(root, identity)
        delivery._publish(root, destination)
    return identity


def verify(root, seal, blender):
    """Reopen the scene and native edit, compare decoded pictures, sound and fresh encodes."""
    import subprocess

    doc = opened(root, seal)
    scene_id = doc["scene_manifest"]
    spec, log = media(root, scene_id)
    need(log == doc["plates"], "receipt ledger")
    subprocess.run(
        [
            blender,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            records.HERE / "shoot.py",
            "--",
            "verify",
            root,
            scene_id,
        ],
        stdin=subprocess.DEVNULL,
        check=True,
    )
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".replay-") as folder:
        edit, exports = _finish(
            root, Path(folder), blender, doc["direction"], spec["width"], check=True
        )
    need(canonical(edit) == canonical(doc["edit"]), "different edit after replay")
    need(canonical(exports) == canonical(doc["delivery"]), "different delivery after replay")
    opened(root, seal)
    return doc


def unique(pairs):
    need(len(pairs) == len(dict(pairs)), "duplicate note field")
    return dict(pairs)


def note_json(raw):
    need(len(raw) <= 4096, "long creative note")
    return json.loads(raw, object_pairs_hook=unique)
