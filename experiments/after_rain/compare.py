"""What did a note actually change? Run after verifying both trusted releases.

Compare decoded frame identities (including intra-frame master and long GOP
review), every camera plate and its receipt, full-range stereo sample deltas
and exact undo. Frame numbers are one-based, sample indices zero-based.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np

from experiments.iris import delivery, finish

from . import beats, production, records
from .records import canonical, need

SOUNDS = {
    "canopy": (),
    "drops": ("first_bead", "runoff", "pool", "last_bead"),
    "pass": ("pass",),
    "reveal": ("reveal",),
    "pushes": ("push_1", "push_2", "push_3"),
    "recovery": ("recovery",),
}


def frames_from_table(data, bytes_per_picture):
    rows = data.decode("ascii").splitlines()
    need("#tb 0: 1/24" in rows and "#hash: SHA256" in rows, "wrong picture clock")
    result = []
    for row in rows:
        if row.startswith("#"):
            continue
        stream, dts, pts, duration, size, signature = map(str.strip, row.split(","))
        i = len(result)
        need(
            (int(stream), int(dts), int(pts), int(duration), int(size))
            == (0, i, i, 1, bytes_per_picture)
            and re.fullmatch("[a-f0-9]{64}", signature),
            "wrong picture order or size",
        )
        result.append(signature)
    need(len(result) == 240, "picture count")
    return result


def movie(file, size):
    data = delivery._ff(
        *delivery._input(file, "mov"),
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "1",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "-",
    )
    w, h = size
    return frames_from_table(data, w * h * (6 if file.name == production.MASTER else 1.5))


def changes(a, b):
    need(len(a) == len(b) == 240, "wrong film length")
    return [i for i, p in enumerate(zip(a, b), 1) if p[0] != p[1]]


def rolls(a, b):
    out = []
    for old, new in zip(a["starts"], b["starts"], strict=True):
        out.extend(range(min(old, new), max(old, new)))
    return out


def _allowed(name, before, after):
    # Independent of the mixer. A timing change can affect the union of
    # its old and new support. A gain change can affect all its events.
    entire = before["gains"][name] != after["gains"][name]
    active = np.zeros(480000, dtype=bool)
    if entire and name == "canopy":
        active[:] = True
    for cue in SOUNDS[name]:
        old = before["timings"][cue]
        new = after["timings"][cue]
        if entire or old != new:
            for first, _, last in (old, new):
                active[(first - 1) * 2000 : last * 2000] = True
    return active


def samples(a, b, active):
    need(a.shape == b.shape == (480000, 2), "wrong stereo clock")
    diff = b.astype(np.int32) - a.astype(np.int32)
    index = np.flatnonzero(np.any(diff, axis=1))
    need(active[index].all(), "sound outside note")
    return {
        "changes": len(index),
        "first": int(index[0]) if len(index) else None,
        "last": int(index[-1]) if len(index) else None,
        "peak_lsb": int(abs(diff).max()),
    }


def audio(roots, old, new):
    (a, first), (b, second) = map(beats.sound, roots)
    mask = np.zeros(480000, dtype=bool)
    result = {}
    for name in SOUNDS:
        allowed = _allowed(name, old, new)
        mask |= allowed
        result[name] = samples(first[name], second[name], allowed)
    for root, mix in zip(roots, (a, b), strict=True):
        pcm = beats.decode(root / "Delivery" / production.MASTER)
        need(np.array_equal(pcm, mix), "master PCM differs")
    return {"stems": result, "mix": samples(a, b, mask)}


def preserved(doc, rev):
    need(
        doc["scene_manifest"] == rev["scene_manifest"] and doc["plates"] == rev["plates"],
        "camera ledger differs",
    )
    plate_files = {str(records.plate(Path("."), i, f)) for i, f in records.coordinates()}
    keys = plate_files | {str(Path(p).with_suffix(".json")) for p in plate_files}
    keys |= {"scene.json", "Scene.blend"}
    need(
        len(plate_files) == 264 and all(doc["files"][k] == rev["files"][k] for k in keys),
        "camera sources changed",
    )
    return len(plate_files)


def titles(roots, size):
    frames = []
    for f in range(209, 241):
        layers = [finish.decoded(r / "Overlays" / f"{f:04}.png", size, "uint8", 4) for r in roots]
        if not np.array_equal(layers[0], layers[1]):
            source = finish.decoded(roots[0] / "Plates" / "04" / f"{f:04}.png", size, "uint16", 3)
            a, b = (finish.composite(source, t) for t in layers)
            if not np.array_equal(a, b):
                frames.append(f)
    return frames


def distinct_undo(undo, roots):
    need(not any(undo.samefile(p) for p in roots), "separate undo")


def compare(parent, seal, revised, other, note, undo=None):
    roots = (parent, revised)
    need(not parent.samefile(revised), "separate packages")
    doc = production.opened(parent, seal)
    rev = production.opened(revised, other)
    need(rev["parent_release"] == seal, "wrong parent")
    count = preserved(doc, rev)
    old, new = doc["direction"], rev["direction"]
    need(canonical(production.direction(note, old)) == canonical(new), "different direction")
    size = tuple(doc["delivery"]["size"])
    need(size == tuple(rev["delivery"]["size"]), "resolution changed")
    cuts = rolls(old, new)
    lettering = titles(roots, size)
    expected = cuts + lettering
    rgb = changes(doc["edit"]["lossless"], rev["edit"]["lossless"])
    need(rgb == expected, "unexpected lossless picture changes")
    master, review = [
        changes(*(movie(r / "Delivery" / name, size) for r in roots))
        for name in (production.MASTER, production.WATCH)
    ]
    need(not set(master) - set(rgb), "master changed outside edit")
    need(not cuts or set(cuts) <= set(master), "roll missing in master")
    need(not lettering or set(lettering).intersection(master), "title missing in master")
    sound = audio(roots, old, new)
    need(master or sound["mix"]["changes"], "master unchanged")
    if undo is not None:
        distinct_undo(undo, roots)
        need(production.opened(undo, seal) == doc, "inexact undo")
    production.opened(parent, seal)
    production.opened(revised, other)
    return {
        "unchanged_plates": count,
        "roll": cuts,
        "titles": lettering,
        "lossless": rgb,
        "master": master,
        "review": review,
        "sound": sound,
        "exact_undo": True if undo else None,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("seal")
    p.add_argument("revised", type=Path)
    p.add_argument("other")
    p.add_argument("--note", type=production.note_json, required=True)
    p.add_argument("--undo", type=Path)
    args = p.parse_args(argv)
    print(json.dumps(compare(**vars(args)), allow_nan=False))


if __name__ == "__main__":
    main()
