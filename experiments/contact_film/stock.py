"""Check trusted local CONTACT packages and records before use.

The caller keeps the expected SHA-256 outside the copy being checked. That
is an integrity check, not authentication of another person's input.
Operate on stationary directories owned by one trusted local operator.
"""

import hashlib
import math
import re
import shutil
import struct
from pathlib import Path

from .plate import digest, fresh, need, physical, read

HERE = Path(__file__).resolve().parent


def camera_owner(parser, args):
    """Only an intentional first capture may start without a receipt."""
    if args.verify and args.owner is None:
        parser.error("--verify requires the original --owner receipt")
    if args.owner is not None and not re.fullmatch("[0-9a-f]{64}", args.owner):
        parser.error("--owner requires a lowercase SHA-256 receipt")
    return args.owner


def sources(names, iris=()):
    lab = HERE.parent / "iris"
    files = [HERE / (n + ".py") for n in names] + [lab / (n + ".py") for n in iris]
    return {str(f.relative_to(HERE.parent)): digest(f) for f in files}


def target(destination, *sources):
    fresh(destination)
    for existing in sources:
        physical(existing, folder=True)
        need(
            not any(parent.samefile(existing) for parent in destination.absolute().parents),
            "destination inside an original",
        )


def tree(root, omit=()):
    items = {}

    def scan(here):
        physical(here, folder=True)
        for p in sorted(here.iterdir()):
            if here == root and p.name in omit:
                continue
            rel = p.relative_to(root).as_posix()
            if p.is_dir():
                items[rel + "/"] = None
                scan(p)
            else:
                items[rel] = digest(p)

    scan(root)
    return items


def sealed(root, pin, filename, code):
    physical(root, folder=True)
    path = root / filename
    need(digest(path) == pin, "unexpected package")
    record = read(path)
    need(record["code"] == code, "different post version")
    need(tree(root, (filename,)) == record["files"], "different contents")
    need(digest(path) == pin, "package changed while checking")
    return record


def picture(path, width, kind):
    height = width * 9 // 16
    header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">IIBB", width, height, 16, kind)
    with physical(path).open("rb") as stream:
        need(stream.read(len(header)) == header, "unexpected image type")


def preflight(folder, pin, hardware, count, width, kind, *, fields=("input", "hardware")):
    """Read the entire sparse capture before adding the first missing frame."""
    physical(folder, folder=True)
    need(type(hardware) is str and hardware.strip(), "expected a render device")
    owner, device = fields
    actual = {p.name for p in folder.iterdir()}
    complete = set()
    for f in range(1, count + 1):
        path = folder / f"{f:04d}.png"
        stamp = path.with_suffix(".json")
        pair = {path.name, stamp.name}
        if pair.isdisjoint(actual):
            continue
        need(pair <= actual, "orphaned picture or receipt")
        row = read(stamp)
        need(
            set(row) == {owner, device, "frame", "seconds", "image"}
            and row[owner] == pin
            and row[device] == hardware
            and type(row["frame"]) is int
            and row["frame"] == f
            and type(row["seconds"]) in (float, int)
            and 0 < row["seconds"] < 3600
            and row["image"] == digest(path),
            "incompatible capture or device",
        )
        picture(path, width, kind)
        complete.update(pair)
    need(complete == actual, "extra exposure files")
    return complete


def duplicate(src, dest, hashes):
    need(tree(src) == hashes, "changed source tree")
    shutil.copytree(src, fresh(dest), symlinks=True)
    need(tree(dest) == hashes, "bad copy")


def camera(root, seal, *, study=None, expected=None):
    """Check exact capture and receipt ledger. Optionally bind a previous ledger."""
    live = study is not None
    name, proj, folder, n = (
        ("object.json", "Live.blend", "Elements", 142)
        if live
        else ("owner.json", "Insert.blend", "Pictures", 74)
    )
    physical(root, folder=True)
    physical(root / folder, folder=True)
    doc = root / name
    need(digest(doc) == seal, "wrong scene receipt")
    info = read(doc)
    need({p.name for p in root.iterdir()} == {name, proj, folder}, "unexpected shoot files")
    src = sources(
        ("bench", "metal", "movement", "plate", "jewel", "stock"),
        ("scene", "barrel", "diaphragm", "delivery"),
    )
    if live:
        src.update(sources(("element",)))
        need(study == info["study"] and src == info["code"], "different solve or object")
        need(info["width"] in (320, 384, 512, 640), "element gate")
    else:
        need(src == info["sources"] and info["width"] == 1920, "macro version or resolution")
    need(
        type(info["width"]) is int
        and type(info["samples"]) is int
        and 8 <= info["samples"] <= (512 if live else 1024)
        and type(info["blender"]) is str
        and bool(info["blender"].strip()),
        "invalid camera capture",
    )
    need(
        info["project"] == digest(root / proj)
        and type(info["turn"]) is int
        and info["turn"] in (-1, 1),
        "changed project or direction",
    )
    photos = set()
    hardware = None
    cost = 0.0
    ledger = hashlib.sha256()
    for f in range(1, n + 1):
        file = root / folder / f"{f:04d}.png"
        stamp = file.with_suffix(".json")
        row = read(stamp)
        need(
            set(row) == {"input", "frame", "image", "hardware", "seconds"},
            "unexpected receipt fields",
        )
        need(
            row["input"] == seal
            and type(row["frame"]) is int
            and row["frame"] == f
            and row["image"] == digest(file),
            "wrong capture or receipt",
        )
        picture(file, info["width"], 6 if live else 2)
        device = row["hardware"]
        need(type(device) is str and device and hardware in (None, device), "different hardware")
        hardware = device
        elapsed = row["seconds"]
        need(
            type(elapsed) in (float, int) and 0 < elapsed < 3600 and math.isfinite(elapsed),
            "exposure time",
        )
        cost += elapsed
        photos.update((file.name, stamp.name))
        ledger.update(bytes.fromhex(digest(stamp)))
    need({p.name for p in (root / folder).iterdir()} == photos, "missing or extra exposure")
    need(digest(doc) == seal, "scene changed")
    fingerprint = ledger.hexdigest()
    if expected is not None:
        need(expected == fingerprint, "different receipt ledger")
    return {
        "scene": seal,
        "study": study,
        "receipts": fingerprint,
        "hardware": hardware,
        "seconds": round(cost, 6),
        "turn": info["turn"],
        "count": n,
        "width": info["width"],
        "samples": info["samples"],
    }
