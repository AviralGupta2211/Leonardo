"""A brief hesitation in one camera shot. No frame interpolation on the plate."""

import math
from pathlib import Path

from . import movement, stock
from .plate import digest, need, physical, read

START, END = 28, 46
EDIT = range(START, END + 1)
HERE = Path(__file__).resolve().parent


def source(f):
    """Monotone local time with the same velocity at each end of the edit."""
    need(math.isfinite(f), "time")
    return f - 2 * movement.ease(f, 28, 35) * (1 - movement.ease(f, 39, 46))


def adjusted(cues, macro):
    first, rest = cues[0], cues[1:]
    need(
        first[0] == macro + 35 and first[1] == "press" and rest[0][0] >= macro + 74, "macro timing"
    )
    return [(macro + 37, "press"), *rest]


def authors():
    return stock.sources(("delay", "recut", "stock"))


def receipt(root, seal, parent, original):
    physical(root, folder=True)
    manifest = root / "hesitation.json"
    need(digest(manifest) == seal, "different variant")
    doc = read(manifest)
    need(
        doc["parent"] == parent and doc["original"] == original and doc["code"] == authors(),
        "wrong version",
    )
    need(
        doc["project"] == digest(root / "Insert.blend") and doc["project"] != original,
        "different geometry owner",
    )
    need(doc["range"] == [START, END] and doc["delay"] == 2, "wrong intervention")
    return doc


def inventory(root, seal, base, *, partial=False):
    import hashlib

    book = base["hardware"]
    receipts = hashlib.sha256()
    seconds = 0.0
    folder = physical(root / "Pictures", folder=True)
    expected = set()
    for f in EDIT:
        file = folder / f"{f:04d}.png"
        stamp = file.with_suffix(".json")
        if partial and not file.exists() and not stamp.exists():
            continue
        r = read(stamp)
        need(
            set(r) == {"input", "frame", "image", "hardware", "seconds"},
            "unexpected receipt fields",
        )
        need(
            r["input"] == seal
            and r["frame"] == f
            and type(r["frame"]) is int
            and r["hardware"] == book
            and r["image"] == digest(file)
            and type(r["seconds"]) in (float, int)
            and 0 < r["seconds"] < 3600,
            "changed replacement",
        )
        stock.picture(file, base["width"], 2)
        expected.update((file.name, stamp.name))
        seconds += r["seconds"]
        receipts.update(bytes.fromhex(digest(stamp)))
    need(expected == {p.name for p in folder.iterdir()}, "wrong exposure interval")
    return {
        "receipts": receipts.hexdigest(),
        "seconds": round(seconds, 6),
        "count": len(expected) // 2,
    }
